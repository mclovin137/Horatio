"""A coleta de evals num Postgres real: do turno aos sinais, da nota à fila de revisão, e do
julgamento ao CSV."""

import csv
import uuid

import httpx
import pytest
from httpx import ASGITransport

from horatio.conversas import revisao, sinais
from horatio.conversas.conversas import criar_conversa, listar_mensagens
from horatio.evals.calibracao import carregar_rotulos
from horatio.evals.exportacao import exportar
from horatio.evals.rag import carregar_golden_rag
from horatio.fila.eventos import Evento
from horatio.fila.executor import ExecutorFalso
from horatio.fila.fila import enfileirar_mensagem
from horatio.fila.worker import processar_um_job
from horatio.nucleo.config import Config
from tests.integracao.conftest import abrir_sessao, app_de_teste, sessao_de

pytestmark = pytest.mark.integracao

NORMAL = {
    "intencao": "duvida",
    "desfecho": "Resolvida",
    "bloqueio": None,
    "escalada_por": None,
    "reprovacoes": 0,
    "motivo_da_reprovacao": None,
    "acoes": ["consultar_base_de_conhecimento"],
    "trechos": 1,
    "documentos": ["cotacao_como_funciona.md"],
    "melhor_nota": 0.9,
    "buscas": 1,
    "acertos_do_cache": 0,
    "duracao_ms": 1200,
    "primeiro_token_ms": 300,
    "tokens_entrada": 900,
    "tokens_saida": 60,
    "versoes": {"gerador": "g"},
}


@pytest.fixture
def responder(pool):
    """Um turno inteiro pela fila e pelo worker; só o grafo é falso."""

    def _responder(pergunta="qual o prazo?", resposta="Até 30 dias.", conversa=None, **mudancas):
        with pool.connection() as conn:
            conversa = conversa or criar_conversa(conn, "c1")
            enfileirar_mensagem(conn, conversa, str(uuid.uuid4()), pergunta, sessao_de("c1"))
            do_turno = {**NORMAL, **mudancas}
            dados = {"conteudo": resposta, "desfecho": "Resolvida", "sinais": do_turno}
            fim = Evento(tipo="message_done", dados=dados)
            processar_um_job(conn, ExecutorFalso([fim]))
            return conversa, listar_mensagens(conn, conversa)[-1]

    return _responder


@pytest.fixture
async def client(banco, pool, sessao):
    """Um operador; para agir como o Cliente, os testes mandam `como_cliente`."""
    async with httpx.AsyncClient(
        transport=ASGITransport(app=app_de_teste(banco, pool)),
        base_url="http://test",
        headers=sessao,
    ) as c:
        yield c


@pytest.fixture
def como_cliente(sessao_do_cliente):
    return sessao_do_cliente


def julgamento(**mudancas) -> dict:
    return {
        "veredito": "reprovada",
        "pergunta": "Quanto vale a cotação?",
        "resposta": "Uns 15 dias.",
        "critica": "São 7 dias.",
        "documento": "cotacao_como_funciona.md",
        "resposta_certa": "7 dias corridos.",
        "sem_dado_pessoal": True,
        **mudancas,
    }


# --- sinais e nota --------------------------------------------------------------------------


def test_sinais_ficam_no_banco_e_nao_seguem_para_o_navegador(pool, monkeypatch):
    publicados = []
    monkeypatch.setattr("horatio.fila.worker.publicar", lambda _c, _k, e: publicados.append(e))
    fim = Evento(
        tipo="message_done",
        dados={"conteudo": "ok", "desfecho": None, "sinais": {**NORMAL, "bloqueio": "manipulacao"}},
    )
    with pool.connection() as conn:
        conversa = criar_conversa(conn, "c1")
        enfileirar_mensagem(conn, conversa, "m1", "oi", sessao_de("c1"))
        processar_um_job(conn, ExecutorFalso([fim]))
        linha = conn.execute("SELECT * FROM sinais_do_turno").fetchone()
    assert linha["bloqueio"] == "manipulacao" and linha["turno"] == "m1"
    assert "manipulacao" not in str(publicados) and "sinais" not in str(publicados)
    assert publicados[-1].dados["avaliavel"] is True


def test_nenhum_texto_da_conversa_vai_para_os_sinais(responder, pool):
    responder("a carga da Acme sumiu", "A Acme pode abrir um chamado.")
    with pool.connection() as conn:
        linha = conn.execute("SELECT * FROM sinais_do_turno").fetchone()
    assert "Acme" not in str(linha) and "sumiu" not in str(linha)


def test_falha_ao_gravar_os_sinais_nao_custa_a_resposta(responder, pool):
    with pool.connection() as conn:
        conn.execute("ALTER TABLE sinais_do_turno ADD COLUMN quebra int NOT NULL")
    _, mensagem = responder()
    assert mensagem.conteudo == "Até 30 dias." and mensagem.avaliavel is False
    with pool.connection() as conn:
        assert conn.execute("SELECT status FROM fila_de_jobs").fetchone()["status"] == "concluido"


async def test_nota_se_da_troca_e_retira(client, responder, como_cliente):
    conversa, mensagem = responder()
    rota = f"/conversas/{conversa}/mensagens/{mensagem.id}/nota"
    for ajudou in (True, False, None):
        assert (
            await client.put(rota, json={"ajudou": ajudou}, headers=como_cliente)
        ).status_code == 204
        ultima = (
            await client.get(f"/conversas/{conversa}/mensagens", headers=como_cliente)
        ).json()[-1]
        assert ultima["ajudou"] is ajudou and ultima["avaliavel"] is True


async def test_nota_so_na_propria_conversa(client, responder, pool, como_cliente):
    conversa, mensagem = responder()
    outra, _ = responder()
    corpo = {"ajudou": False}
    proibidas = [
        (conversa, mensagem.id, abrir_sessao(pool, "outro", "CLIENTE")),
        (outra, mensagem.id, como_cliente),
        (conversa, "nao-e-uuid", como_cliente),
    ]
    for da_conversa, da_mensagem, cabecalhos in proibidas:
        rota = f"/conversas/{da_conversa}/mensagens/{da_mensagem}/nota"
        assert (await client.put(rota, json=corpo, headers=cabecalhos)).status_code == 404
    assert (await client.get("/atendente/revisoes")).json() == []


# --- fila de revisão ------------------------------------------------------------------------


async def test_so_entra_na_fila_o_que_deu_sinal_de_problema(client, responder, como_cliente):
    responder("tudo certo?")
    responder("reprovada?", reprovacoes=1, motivo_da_reprovacao="fora_do_contexto")
    responder("sem trecho?", trechos=0)
    conversa, mensagem = responder("não ajudou?")
    await client.put(
        f"/conversas/{conversa}/mensagens/{mensagem.id}/nota",
        json={"ajudou": False},
        headers=como_cliente,
    )
    fila = (await client.get("/atendente/revisoes")).json()
    assert [i["pergunta"] for i in fila] == ["não ajudou?", "sem trecho?", "reprovada?"]
    numeros = (await client.get("/atendente/qualidade")).json()
    assert numeros["para_revisar"] == 3 and numeros["respostas"] == 4
    assert (numeros["com_nota"], numeros["ajudaram"], numeros["reprovadas"]) == (1, 0, 1)
    assert numeros["buscas"] == 4 and numeros["mediana_ms"] == 1200
    assert (numeros["p95_primeiro_token_ms"], numeros["tokens_entrada"]) == (300, 3600)
    todas = (await client.get("/atendente/revisoes?todas=true")).json()
    assert len(todas) == 4 and todas[0]["pergunta"] == "não ajudou?"


async def test_resposta_antiga_sai_da_fila(client, responder, pool):
    responder(reprovacoes=1)
    with pool.connection() as conn:
        conn.execute("UPDATE sinais_do_turno SET criado_em = now() - interval '31 days'")
    assert (await client.get("/atendente/revisoes")).json() == []


async def test_detalhe_traz_a_conversa_ate_a_resposta_e_o_texto_sem_contato(client, responder):
    conversa, _ = responder("oi", "Olá!")
    _, alvo = responder("sou da Acme, a@b.com, (62) 99999-1234", "Certo.", conversa, reprovacoes=1)
    responder("depois", "depois", conversa)
    detalhe = (await client.get(f"/atendente/revisoes/{alvo.id}")).json()
    assert [m["conteudo"] for m in detalhe["conversa"]][:2] == ["oi", "Olá!"]
    assert detalhe["conversa"][-1]["id"] == alvo.id
    assert detalhe["pergunta_sugerida"] == "sou da Acme, [E-MAIL], [TELEFONE]"


async def test_detalhe_traz_trechos_acoes_e_medidas(client, pool, como_cliente):
    trecho = {"documento": "extravio.md", "indice": 1, "texto": "10 dias úteis", "nota": 0.8}
    chamada = {"nome": "rastrear_embarque", "args": {"nota_fiscal": 1}, "resultado": "nada"}
    dados = {
        "conteudo": "ok",
        "desfecho": "Resolvida",
        "sinais": NORMAL,
        "detalhes": {"trechos": [trecho], "chamadas": [chamada]},
    }
    with pool.connection() as conn:
        conversa = criar_conversa(conn, "c1")
        enfileirar_mensagem(conn, conversa, "m1", "cadê?", sessao_de("c1"))
        processar_um_job(conn, ExecutorFalso([Evento(tipo="message_done", dados=dados)]))
        mensagem = listar_mensagens(conn, conversa)[-1]
    rota = f"/atendente/revisoes/{mensagem.id}"
    detalhe = (await client.get(rota)).json()
    assert detalhe["trechos"] == [trecho] and detalhe["chamadas"] == [chamada]
    assert detalhe["medidas"]["tokens_entrada"] == 900
    assert detalhe["medidas"]["versoes"] == {"gerador": "g"}
    assert (await client.get(rota, headers=como_cliente)).status_code == 403


async def test_julgada_sai_da_fila_e_nao_se_julga_duas_vezes(client, responder, pool):
    _, mensagem = responder(reprovacoes=1)
    rota = f"/atendente/revisoes/{mensagem.id}"
    assert (await client.post(rota, json=julgamento())).status_code == 204
    assert (await client.get("/atendente/revisoes")).json() == []
    assert (await client.post(rota, json=julgamento())).status_code == 404
    with pool.connection() as conn:
        assert revisao.revisar(conn, mensagem.id, "descartada", dias=30) is False


@pytest.mark.parametrize(
    "mudanca",
    [
        {"sem_dado_pessoal": False},
        {"critica": "  "},
        {"pergunta": ""},
        {"documento": None},
        {"resposta_certa": None},
        {"documento": "nao_existe.md"},
        {"documento": "../config.py"},
    ],
)
async def test_julgamento_incompleto_e_recusado(client, responder, mudanca):
    _, mensagem = responder(reprovacoes=1)
    resposta = await client.post(f"/atendente/revisoes/{mensagem.id}", json=julgamento(**mudanca))
    assert resposta.status_code == 422
    assert len((await client.get("/atendente/revisoes")).json()) == 1


async def test_descarte_nao_guarda_texto(client, responder, pool):
    _, mensagem = responder(reprovacoes=1)
    corpo = julgamento(veredito="descartada")
    assert (await client.post(f"/atendente/revisoes/{mensagem.id}", json=corpo)).status_code == 204
    with pool.connection() as conn:
        linha = conn.execute("SELECT * FROM revisoes_de_eval").fetchone()
        assert revisao.casos_revisados(conn) == []
    assert linha["pergunta"] is None and linha["resposta"] is None and linha["critica"] is None


# --- exportação -----------------------------------------------------------------------------


async def test_revisados_viram_csv_que_os_evals_leem(client, responder, pool, tmp_path):
    for mudancas in (
        {},
        {
            "veredito": "aprovada",
            "documento": None,
            "resposta_certa": None,
            "resposta": 'Com "aspas",\ne linha',
            "critica": "certa",
        },
    ):
        _, mensagem = responder(reprovacoes=1)
        await client.post(f"/atendente/revisoes/{mensagem.id}", json=julgamento(**mudancas))
    with pool.connection() as conn:
        casos = revisao.casos_revisados(conn)
    for _ in range(2):  # exportar de novo não duplica
        assert exportar(casos, tmp_path) == {"rotulos_humanos.csv": 2, "golden_rag.csv": 1}
    rotulos = carregar_rotulos(tmp_path / "rotulos_humanos.csv")
    assert [r.aprovada for r in rotulos] == [False, True]
    assert rotulos[1].resposta == 'Com "aspas",\ne linha'
    (linha,) = carregar_golden_rag(tmp_path / "golden_rag.csv")
    assert linha.documento_esperado == "cotacao_como_funciona.md" and linha.origem == "real"
    with (tmp_path / "rotulos_humanos.csv").open(encoding="utf-8") as arquivo:
        assert next(csv.reader(arquivo)) == [
            "mensagem",
            "resposta",
            "rotulo",
            "critica",
            "revisado",
        ]


async def test_texto_revisado_e_apagado_no_prazo(client, responder, pool):
    _, mensagem = responder(reprovacoes=1)
    await client.post(f"/atendente/revisoes/{mensagem.id}", json=julgamento())
    with pool.connection() as conn:
        conn.execute("UPDATE revisoes_de_eval SET apaga_em = now()")
        assert revisao.casos_revisados(conn) == []
    responder()  # o próximo turno faz a limpeza
    with pool.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM revisoes_de_eval").fetchone()["n"] == 0


def test_numeros_sem_nenhuma_resposta(pool):
    with pool.connection() as conn:
        numeros = sinais.numeros(conn, 30)
    assert numeros["respostas"] == 0 and numeros["mediana_ms"] is None


def test_limpar_o_cache_esquece_tudo(pool):
    from horatio.rag.cache import limpar

    with pool.connection() as conn:
        conn.execute(
            "INSERT INTO cache_da_busca VALUES ('a', '[]', now() + interval '1 day'), "
            "('b', '[]', now() + interval '1 day')"
        )
        assert (limpar(conn), limpar(conn)) == (2, 0)


def test_comandos_que_usam_o_banco_rodam(banco, monkeypatch, tmp_path):
    from typer.testing import CliRunner

    from horatio import cli

    monkeypatch.setattr(cli, "config", lambda: Config(database_url=banco, modelos_falsos=True))
    for comando, esperado in (
        (["cache", "limpar"], "perguntas esquecidas: 0"),
        (["evals", "exportar", "--pasta", str(tmp_path)], "golden_rag.csv: 0 caso(s)"),
    ):
        resultado = CliRunner().invoke(cli.app, comando)
        assert resultado.exit_code == 0, resultado.output
        assert esperado in resultado.output.replace("\n", "")


async def test_quem_revisa_ve_a_resposta_que_o_cliente_nao_recebeu(client, pool, monkeypatch):
    publicados = []
    monkeypatch.setattr("horatio.fila.worker.publicar", lambda _c, _k, e: publicados.append(e))
    ruim = {**NORMAL, "reprovacoes": 2, "escalada_por": "guardrail_saida"}
    dados = {
        "conteudo": "Um atendente continua.",
        "desfecho": "Escalada",
        "sinais": ruim,
        "reprovada": "Foi culpa deles. CPF 123.456.789-09",
    }
    with pool.connection() as conn:
        conversa = criar_conversa(conn, "c1")
        enfileirar_mensagem(conn, conversa, "m1", "e aí?", sessao_de("c1"))
        processar_um_job(conn, ExecutorFalso([Evento(tipo="message_done", dados=dados)]))
        mensagem = listar_mensagens(conn, conversa)[-1]
    assert "culpa" not in str(publicados) and "culpa" not in mensagem.conteudo
    detalhe = (await client.get(f"/atendente/revisoes/{mensagem.id}")).json()
    assert detalhe["reprovada"] == "Foi culpa deles. CPF [CPF MASCARADO]"
    assert detalhe["resposta_sugerida"] == detalhe["reprovada"]
    with pool.connection() as conn:
        assert revisao.apagar_reprovadas(conn, 30) == 0
        revisao.revisar(conn, mensagem.id, "descartada", dias=30)
        assert revisao.apagar_reprovadas(conn, 30) == 1


def test_relatorio_final_le_as_execucoes_gravadas(banco, pool, monkeypatch):
    from typer.testing import CliRunner

    from horatio import cli
    from horatio.evals.execucoes import salvar_completa

    contexto = {"modelos_falsos": False, "gerador": "g", "juiz": "j", "n": 1}
    caso = {"posicao": 1, "fidelidade": None, "relevancia": None, "erro": None}
    with pool.connection() as conn:
        salvar_completa(conn, "rag", contexto=contexto, resumo={}, casos=[caso])
    monkeypatch.setattr(cli, "config", lambda: Config(database_url=banco, modelos_falsos=True))
    saida = CliRunner().invoke(cli.evals, ["relatorio"]).output
    assert "| Recall@5 da busca | 100,0% | 1 de 1 | 85% ou mais | atingida |" in saida
