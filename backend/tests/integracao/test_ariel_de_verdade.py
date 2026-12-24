"""O contrato com o Ariel, contra o Ariel de verdade. Só roda com `ARIEL_DE_TESTE_URL`: quem sobe
tudo é `scripts/teste/integracao-ariel.sh`. Aqui o Ariel falso não ajuda: ele repete o que nós
achamos que a API responde."""

import os
import uuid
from datetime import UTC, date, datetime

import httpx
import pytest

from horatio.acoes.chamado import StoreDeChamadosEmMemoria
from horatio.acoes.tools import ContextoDoTurno, criar_tools
from horatio.ariel.cliente import ArielHttp, CredenciaisRecusadas, entrar, sair
from horatio.ariel.tipos import PedidoDeCotacao, SessaoDoArielVencida
from horatio.nucleo.falsos import ModeloFalso
from horatio.rag.busca import RetrieverFalso

URL = os.environ.get("ARIEL_DE_TESTE_URL", "")
OPERADOR = (
    os.environ.get("ARIEL_OPERADOR_EMAIL", "operador@ariel.test"),
    os.environ.get("ARIEL_OPERADOR_SENHA", "senha-local-do-e2e"),
)
SENHA = "senha-de-teste-1"
NOTA = 45678

pytestmark = [
    pytest.mark.integracao,
    pytest.mark.skipif(not URL, reason="sem ARIEL_DE_TESTE_URL"),
]


class Painel:
    """Quem prepara os dados, com a API que o Horatio não usa."""

    def __init__(self, email: str, senha: str) -> None:
        self.http = httpx.Client(base_url=URL, timeout=20)
        self._csrf()
        dados = {"username": email, "password": senha}
        self.http.post("/api/login", data=dados).raise_for_status()
        # O cookie vem como Secure, e o Ariel do teste não tem HTTPS.
        sessao = self.http.cookies["JSESSIONID"]
        self.http = httpx.Client(base_url=URL, timeout=20)
        self.http.cookies.set("JSESSIONID", sessao)
        self._csrf()

    def _csrf(self) -> None:
        self.http.get("/api/csrf").raise_for_status()
        self.http.headers["X-XSRF-TOKEN"] = self.http.cookies["XSRF-TOKEN"]

    def criar(self, caminho: str, **corpo) -> dict:
        resposta = self.http.post(caminho, json=corpo)
        assert resposta.is_success, (caminho, resposta.status_code, resposta.text)
        return resposta.json() if resposta.content else {}


@pytest.fixture(scope="module")
def contas() -> dict[str, str]:
    """Uma transportadora com tabela de GO para SP, um cliente com um embarque e outro sem nada."""
    operador = Painel(*OPERADOR)
    transportadora = operador.criar(
        "/api/transportadoras", cnpj="12ABC34501DE35", nome="Ventania Express"
    )["id"]
    tabela = operador.criar(
        "/api/tabelas",
        transportadoraId=transportadora,
        ufOrigem="GO",
        ufDestino="SP",
        inicio=date.today().isoformat(),
        condicoes={
            "freteMinimoCentavos": 4500,
            "adValoremBp": 30,
            "grisBp": 15,
            "pedagio100kgCentavos": 420,
            "tdeCentavos": 0,
            "prazoDiasUteis": 3,
        },
        faixasCsv="de_kg;ate_kg;valor_kg_centavos\n0;100;95\n100;;78",
    )["id"]
    operador.criar(f"/api/tabelas/{tabela}/publicacao")
    emails = {}
    for quem, cnpj in (("dono", "98ZYX76501DE10"), ("curioso", "98ZYX76501DE29")):
        cliente = operador.criar("/api/clientes", cnpj=cnpj, nome=quem)["id"]
        emails[quem] = f"{quem}-{uuid.uuid4().hex[:8]}@horatio.test"
        operador.criar(
            "/api/usuarios", email=emails[quem], senha=SENHA, papel="CLIENTE", clienteId=cliente
        )
    dono = Painel(emails["dono"], SENHA)
    cotacao = dono.criar(
        "/api/cotacoes",
        ufOrigem="GO",
        ufDestino="SP",
        pesoKg=250,
        cubagemDm3=800,
        valorNotaCentavos=1_000_000,
    )
    dono.criar(
        "/api/embarques",
        cotacaoId=cotacao["id"],
        transportadoraId=transportadora,
        notas=[{"cnpjEmissor": "98ZYX76501DE10", "serie": 1, "numero": NOTA}],
    )
    return emails


def _como(email: str) -> ArielHttp:
    return ArielHttp(URL, entrar(URL, email, SENHA)[0])


def test_login_diz_o_papel_e_a_saida_derruba_a_sessao(contas):
    with pytest.raises(CredenciaisRecusadas):
        entrar(URL, contas["dono"], "senha-errada-1")
    cookie, usuario = entrar(URL, contas["dono"], SENHA)
    assert (usuario.email, usuario.papel) == (contas["dono"], "CLIENTE")
    assert ArielHttp(URL, cookie).embarques()
    sair(URL, cookie)
    with pytest.raises(SessaoDoArielVencida):
        ArielHttp(URL, cookie).embarques()


def test_rastreio_por_nota_e_por_chave(contas):
    ariel = _como(contas["dono"])
    [embarque] = ariel.buscar(nota=NOTA)
    assert len(embarque.chave_cte) == 44
    assert ariel.buscar(chave_cte=embarque.chave_cte) == [embarque]
    assert ariel.rastrear(embarque).estado == "CTE_AUTORIZADO"


def test_outro_cliente_nao_ve_nada_do_embarque(contas):
    [embarque] = _como(contas["dono"]).buscar(nota=NOTA)
    curioso = _como(contas["curioso"])
    assert curioso.embarques() == []
    assert curioso.buscar(nota=NOTA) == []
    assert curioso.buscar(chave_cte=embarque.chave_cte) == []


def test_cotacao_volta_com_preco_e_data(contas):
    cotacao = _como(contas["dono"]).cotar(PedidoDeCotacao("GO", "SP", 250, 800, 1_000_000))
    assert cotacao.opcoes[0].transportadora == "Ventania Express"
    assert abs((datetime.now(UTC) - cotacao.criada_em).total_seconds()) < 120


def test_as_acoes_do_chat_no_ariel(contas):
    ariel = _como(contas["dono"])
    turno = ContextoDoTurno(contas["dono"], "CLIENTE", "sessao", "conversa", [])
    acoes = {
        a.name: a
        for a in criar_tools(
            turno,
            abrir_ariel=lambda _: ariel,
            chamados=StoreDeChamadosEmMemoria(),
            retriever=RetrieverFalso([]),
            trabalhador=ModeloFalso([]),
        )
    }
    assert "aguardando a coleta" in acoes["rastrear_embarque"].invoke({"nota_fiscal": NOTA})
    assert "aguardando a coleta" in acoes["listar_embarques"].invoke({})
