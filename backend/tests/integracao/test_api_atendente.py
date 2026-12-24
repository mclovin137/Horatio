"""API HTTP com uma sessão aberta: rotas de Cliente e de Atendente, mascaramento na borda,
Memória Procedural e health check sem sessão. A exigência da sessão em cada rota é testada em
`test_acesso.py`."""

import re

import httpx
import pytest
from httpx import ASGITransport

from horatio.acoes.chamado import ResumoDoChamado, StoreDeChamadosPostgres
from horatio.ariel.falso import ArielFalso
from horatio.ariel.tipos import ArielForaDoAr, SessaoDoArielVencida
from horatio.conversas.conversas import criar_conversa, gravar_mensagem
from horatio.fila.fila import MENSAGENS_NA_FILA_POR_USUARIO
from horatio.memoria.procedural import MemoriaProcedural
from horatio.memoria.store import criar_store_em_memoria
from tests.integracao.conftest import abrir_sessao, app_de_teste

pytestmark = pytest.mark.integracao


class MemoriaEmDicionario:
    def __init__(self):
        self.textos: dict[str, str] = {}
        self.preferencias: dict[str, list[str]] = {}

    def ler(self, usuario_id: str) -> str:
        return self.textos.get(usuario_id, "")

    def escrever(self, usuario_id: str, texto: str) -> None:
        self.textos[usuario_id] = texto

    def ler_preferencias(self, usuario_id: str) -> list[str]:
        return self.preferencias.get(usuario_id, [])

    def escrever_preferencias(self, usuario_id: str, itens: list[str]) -> None:
        self.preferencias[usuario_id] = list(itens)


@pytest.fixture
def memoria():
    return MemoriaEmDicionario()


def _app(banco, pool, **kwargs):
    return app_de_teste(banco, pool, **kwargs)


@pytest.fixture
def CLIENTE(sessao_do_cliente):  # noqa: N802
    return sessao_do_cliente


@pytest.fixture
def OUTRO(pool):  # noqa: N802
    return abrir_sessao(pool, "c2", "CLIENTE")


@pytest.fixture
async def client(banco, pool, memoria, sessao):
    app = _app(banco, pool, memoria_procedural=memoria)
    transporte = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transporte, base_url="http://test", headers=sessao) as c:
        yield c


# --- Atendente ---------------------------------------------------------------------------


async def test_chamados_e_conversa_do_chamado(client, pool):
    with pool.connection() as conn:
        conversa_id = criar_conversa(conn, "c1")
        gravar_mensagem(conn, conversa_id, "cliente", "quero falar com humano", "m1")
        gravar_mensagem(conn, conversa_id, "assistente", "encaminhando")
    chamado = StoreDeChamadosPostgres(pool).criar(
        conversa_id,
        "c1",
        ResumoDoChamado(resumo="Quer humano", categoria="outro", prioridade="alta"),
    )

    lista = await client.get("/atendente/chamados")
    assert lista.status_code == 200
    assert [t["id"] for t in lista.json()] == [chamado.id]

    detalhe = await client.get(f"/atendente/chamados/{chamado.id}/conversa")
    assert detalhe.status_code == 200
    assert detalhe.json()["chamado"]["resumo"] == "Quer humano"
    assert [m["conteudo"] for m in detalhe.json()["mensagens"]] == [
        "quero falar com humano",
        "encaminhando",
    ]
    inexistente = "00000000-0000-0000-0000-000000000000"
    resp = await client.get(f"/atendente/chamados/{inexistente}/conversa")
    assert resp.status_code == 404


ROTA_DA_MEMORIA = "/atendente/usuarios/c1/memoria-procedural"


async def test_memoria_procedural_roundtrip(client, memoria):
    vazio = await client.get(ROTA_DA_MEMORIA)
    assert vazio.status_code == 200
    assert vazio.json() == {"texto": "", "preferencias": []}

    escrito = await client.put(ROTA_DA_MEMORIA, json={"texto": "Sempre tratar por 'senhor'."})
    assert escrito.status_code == 200
    assert escrito.json() == {"texto": "Sempre tratar por 'senhor'.", "preferencias": []}
    assert memoria.textos["c1"] == "Sempre tratar por 'senhor'."

    lido = await client.get(ROTA_DA_MEMORIA)
    assert lido.json() == {"texto": "Sempre tratar por 'senhor'.", "preferencias": []}


async def test_get_traz_as_preferencias_pedidas_pelo_cliente(client, memoria):
    memoria.escrever("c1", "Não oferecer cupom.")
    memoria.escrever_preferencias("c1", ["Responder em maiúsculas", "Chamar de Aninha"])

    lido = await client.get(ROTA_DA_MEMORIA)

    assert lido.json() == {
        "texto": "Não oferecer cupom.",
        "preferencias": ["Responder em maiúsculas", "Chamar de Aninha"],
    }


async def test_put_sem_preferencias_nao_mexe_nelas(client, memoria):
    memoria.escrever_preferencias("c1", ["Responder em maiúsculas"])

    escrito = await client.put(ROTA_DA_MEMORIA, json={"texto": "Tom formal."})

    assert escrito.json() == {"texto": "Tom formal.", "preferencias": ["Responder em maiúsculas"]}
    assert memoria.preferencias["c1"] == ["Responder em maiúsculas"]


async def test_put_com_preferencias_substitui_a_lista_e_o_atendente_apaga(client, memoria):
    memoria.escrever_preferencias("c1", ["Responder em maiúsculas", "Chamar de Aninha"])

    uma = await client.put(
        ROTA_DA_MEMORIA, json={"texto": "", "preferencias": ["Chamar de Aninha"]}
    )
    assert uma.json() == {"texto": "", "preferencias": ["Chamar de Aninha"]}

    todas = await client.put(ROTA_DA_MEMORIA, json={"texto": "", "preferencias": []})
    assert todas.json() == {"texto": "", "preferencias": []}
    assert memoria.preferencias["c1"] == []


async def test_put_recusa_preferencias_acima_dos_limites(client, memoria):
    seis = [f"Preferência {i}" for i in range(6)]
    longa = ["x" * 121]

    for preferencias in (seis, longa):
        resp = await client.put(ROTA_DA_MEMORIA, json={"texto": "", "preferencias": preferencias})
        assert resp.status_code == 422
    assert "c1" not in memoria.preferencias


async def test_put_com_a_memoria_de_verdade_normaliza_as_preferencias(banco, pool, sessao):
    real = MemoriaProcedural(criar_store_em_memoria())
    real.escrever_preferencias("c1", ["Responder em maiúsculas"])
    app = _app(banco, pool, memoria_procedural=real)

    async with httpx.AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=sessao
    ) as c:
        resp = await c.put(
            ROTA_DA_MEMORIA,
            json={
                "texto": " Tom formal. ",
                "preferencias": ["  Chamar de Aninha ", "chamar de ANINHA"],
            },
        )

    assert resp.json() == {"texto": "Tom formal.", "preferencias": ["Chamar de Aninha"]}


async def test_memoria_procedural_sem_implementacao_devolve_503(banco, pool, sessao):
    app = _app(banco, pool)
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        resp = await c.get("/atendente/usuarios/c1/memoria-procedural", headers=sessao)
    assert resp.status_code == 503


# --- Cliente -----------------------------------------------------------------------------


async def test_cliente_cria_e_lista_conversas(client, CLIENTE, OUTRO):
    criada = await client.post("/conversas", headers=CLIENTE, json={"titulo": "Oi"})
    assert criada.status_code == 201
    conversa_id = criada.json()["id"]

    lista = await client.get("/conversas", headers=CLIENTE)
    assert [c["id"] for c in lista.json()] == [conversa_id]
    assert lista.json()[0]["status"] == "aberta"

    detalhe = await client.get(f"/conversas/{conversa_id}", headers=CLIENTE)
    assert detalhe.status_code == 200
    assert detalhe.json()["titulo"] == "Oi"

    outro = await client.get(f"/conversas/{conversa_id}", headers=OUTRO)
    assert outro.status_code == 404
    assert (await client.get("/conversas", headers=OUTRO)).json() == []


async def test_enviar_mensagem_e_idempotente_por_message_id(client, pool, CLIENTE, OUTRO):
    conversa_id = (await client.post("/conversas", headers=CLIENTE, json={})).json()["id"]
    corpo = {"message_id": "m-1", "conteudo": "olá"}
    rota = f"/conversas/{conversa_id}/mensagens"

    primeira = await client.post(rota, headers=CLIENTE, json=corpo)
    segunda = await client.post(rota, headers=CLIENTE, json=corpo)

    assert primeira.status_code == 202
    assert primeira.json() == {"enfileirada": True, "conteudo": "olá"}
    assert segunda.status_code == 202 and segunda.json()["enfileirada"] is False
    mensagens = await client.get(rota, headers=CLIENTE)
    assert [m["conteudo"] for m in mensagens.json()] == ["olá"]
    outro = await client.post(rota, headers=OUTRO, json=corpo)
    assert outro.status_code == 404
    with pool.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM fila_de_jobs").fetchone()["n"] == 1


async def test_dado_sensivel_e_mascarado_na_borda_antes_de_qualquer_gravacao(client, pool, CLIENTE):
    conversa_id = (await client.post("/conversas", headers=CLIENTE, json={})).json()["id"]
    texto = "meu cartão é 4111 1111 1111 1111 e o cvv 123"

    resp = await client.post(
        f"/conversas/{conversa_id}/mensagens",
        headers=CLIENTE,
        json={"message_id": "m-1", "conteudo": texto},
    )

    assert resp.json()["conteudo"] == "meu cartão é [CARTÃO MASCARADO] e o cvv [CVV MASCARADO]"
    with pool.connection() as conn:
        transcript = conn.execute("SELECT conteudo FROM mensagens").fetchone()["conteudo"]
        job = conn.execute("SELECT payload FROM fila_de_jobs").fetchone()["payload"]
        titulo = conn.execute("SELECT titulo FROM conversas").fetchone()["titulo"]
    for gravado in (transcript, job["conteudo"], titulo):
        assert "4111" not in gravado and "123" not in gravado


async def test_primeira_mensagem_vira_o_titulo_da_conversa(client, CLIENTE):
    conversa_id = (await client.post("/conversas", headers=CLIENTE, json={})).json()["id"]
    rota = f"/conversas/{conversa_id}/mensagens"

    await client.post(
        rota, headers=CLIENTE, json={"message_id": "a", "conteudo": "Qual a garantia?"}
    )
    await client.post(rota, headers=CLIENTE, json={"message_id": "b", "conteudo": "E o frete?"})

    detalhe = await client.get(f"/conversas/{conversa_id}", headers=CLIENTE)
    assert detalhe.json()["titulo"] == "Qual a garantia?"


async def test_mensagem_vazia_e_rejeitada(client, CLIENTE):
    conversa_id = (await client.post("/conversas", headers=CLIENTE, json={})).json()["id"]

    resp = await client.post(
        f"/conversas/{conversa_id}/mensagens",
        headers=CLIENTE,
        json={"message_id": "m-1", "conteudo": ""},
    )

    assert resp.status_code == 422


async def test_health(client, banco, pool):
    ok = await client.get("/health")
    assert ok.status_code == 200
    assert ok.json() == {"status": "ok", "postgres": True, "qdrant": True}

    app = _app(banco, pool, qdrant=lambda: False)
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        falho = await c.get("/health")
    assert falho.status_code == 503
    assert falho.json()["qdrant"] is False


# --- quem pode o quê ------------------------------------------------------------------------


async def test_o_dono_da_conversa_vem_da_sessao_e_nao_do_navegador(client, CLIENTE, OUTRO):
    await client.post("/conversas", headers=CLIENTE, json={"titulo": "Minha"})
    forjado = {**OUTRO, "X-Usuario-Id": "c1", "X-Cliente-Id": "c1"}

    lista = await client.get("/conversas?usuario_id=c1", headers=forjado)

    assert lista.json() == []


async def test_cliente_nao_entra_nas_telas_da_equipe(client, banco, pool, CLIENTE):
    rotas = [
        (metodo.upper(), caminho)
        for caminho, metodos in _app(banco, pool).openapi()["paths"].items()
        for metodo in metodos
        if caminho.startswith(("/atendente", "/avaliacao"))
    ]
    assert len(rotas) >= 12
    for metodo, caminho in rotas:
        url = re.sub(r"\{\w+\}", "00000000-0000-0000-0000-000000000000", caminho)
        resp = await client.request(metodo, url, headers=CLIENTE, json={})
        assert resp.status_code == 403, (metodo, caminho)


async def test_atendente_responde_e_o_chamado_fecha_uma_vez(client, pool):
    with pool.connection() as conn:
        conversa_id = criar_conversa(conn, "c1")
    resumo = ResumoDoChamado(resumo="r", categoria="avaria", prioridade="alta")
    chamado = StoreDeChamadosPostgres(pool).criar(conversa_id, "c1", resumo, 3)
    rota = f"/atendente/chamados/{chamado.id}/resposta"

    assert (await client.post(rota, json={"resposta": "  ok "})).status_code == 422
    assert (await client.post(rota, json={"resposta": "Vamos coletar amanhã."})).status_code == 204
    repetida = await client.post(rota, json={"resposta": "Outra resposta."})
    assert repetida.status_code == 409

    [na_lista] = (await client.get("/atendente/chamados")).json()
    assert (na_lista["status"], na_lista["resposta"]) == ("resolvido", "Vamos coletar amanhã.")
    assert na_lista["respondido_por"] == "operador@horatio.test"
    with pool.connection() as conn:
        job = conn.execute("SELECT tipo, payload FROM fila_de_jobs").fetchall()
    assert job == [{"tipo": "resposta_do_chamado", "payload": {"chamado_id": chamado.id}}]


async def test_embarques_do_painel_e_as_falhas_do_ariel(client, banco, pool, CLIENTE):
    lista = (await client.get("/embarques", headers=CLIENTE)).json()
    assert [e["estado"] for e in lista] == ["EM_TRANSITO", "EM_TRANSITO", "ENTREGUE", "ENTREGUE"]
    assert set(lista[0]) == {"id", "chave_cte", "previsao", "estado", "atraso", "avaria"}

    for erro, status in ((SessaoDoArielVencida(), 409), (ArielForaDoAr("x"), 502)):
        app = _app(banco, pool, abrir_ariel=lambda _s, erro=erro: ArielFalso(erro))
        async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            assert (await c.get("/embarques", headers=CLIENTE)).status_code == status


async def test_titulo_da_conversa_tambem_e_mascarado(client, CLIENTE):
    await client.post("/conversas", headers=CLIENTE, json={"titulo": "CPF 529.982.247-25"})
    [conversa] = (await client.get("/conversas", headers=CLIENTE)).json()
    assert "529" not in conversa["titulo"]


async def test_quem_enche_a_fila_espera_e_nao_atrasa_os_outros(client, CLIENTE, OUTRO):
    async def enviar(cabecalhos, i):
        nova = await client.post("/conversas", headers=cabecalhos, json={})
        rota = f"/conversas/{nova.json()['id']}/mensagens"
        corpo = {"message_id": str(i), "conteudo": "oi"}
        return (await client.post(rota, headers=cabecalhos, json=corpo)).status_code

    codigos = [await enviar(CLIENTE, i) for i in range(MENSAGENS_NA_FILA_POR_USUARIO + 2)]
    assert codigos == [202] * MENSAGENS_NA_FILA_POR_USUARIO + [429, 429]
    assert await enviar(OUTRO, 0) == 202
