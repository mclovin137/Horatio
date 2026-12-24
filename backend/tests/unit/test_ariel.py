"""O adaptador HTTP do Ariel, contra um servidor falso com as mesmas rotas e o mesmo CSRF."""

import json

import httpx
import pytest

from horatio.ariel import cliente
from horatio.ariel.cliente import ArielHttp, CredenciaisRecusadas, LoginsDemais
from horatio.ariel.tipos import (
    ArielForaDoAr,
    ArielRecusou,
    Embarque,
    PedidoDeCotacao,
    SessaoDoArielVencida,
    UsuarioDoAriel,
)

URL = "http://ariel.test"
PEDIDO = PedidoDeCotacao("SP", "GO", 500, 2000, 1_000_000)
EMBARQUE = {
    "id": 7,
    "chaveCte": "1" * 44,
    "previsao": "2026-12-22",
    "clienteId": 3,
    "totalCentavos": 9,
}


class Servidor:
    """Responde como o Ariel: sessão por cookie, CSRF em toda escrita."""

    def __init__(self, **respostas: httpx.Response) -> None:
        self.respostas = respostas
        self.pedidos: list[httpx.Request] = []

    def __call__(self, pedido: httpx.Request) -> httpx.Response:
        self.pedidos.append(pedido)
        caminho = pedido.url.path
        if caminho == "/api/csrf":
            return httpx.Response(204, headers={"set-cookie": "XSRF-TOKEN=t1; Path=/"})
        if pedido.method == "POST" and pedido.headers.get("x-xsrf-token") != "t1":
            return httpx.Response(403)
        chave = caminho.removeprefix("/api/").split("/")[0]
        if chave in self.respostas:
            return self.respostas[chave]
        if chave == "login":
            return httpx.Response(204, headers={"set-cookie": "JSESSIONID=s1; Path=/; HttpOnly"})
        if "JSESSIONID=s1" not in pedido.headers.get("cookie", ""):
            return httpx.Response(401)
        if chave == "eu":
            return httpx.Response(
                200, json={"email": "a@b.test", "papel": "CLIENTE", "clienteId": 3}
            )
        return httpx.Response(204)

    @property
    def transporte(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def ariel(servidor: Servidor, cookie: str = "s1") -> ArielHttp:
    return ArielHttp(URL, cookie, transporte=servidor.transporte)


def test_login_devolve_o_cookie_e_quem_entrou():
    servidor = Servidor()

    entrou = cliente.entrar(URL, "a@b.test", "segredo", transporte=servidor.transporte)

    assert entrou == ("s1", UsuarioDoAriel("a@b.test", "CLIENTE"))
    assert b"password=segredo" in servidor.pedidos[1].content


@pytest.mark.parametrize(
    ("status", "erro"), [(401, CredenciaisRecusadas), (429, LoginsDemais), (500, ArielForaDoAr)]
)
def test_login_recusado(status, erro):
    servidor = Servidor(login=httpx.Response(status))

    with pytest.raises(erro):
        cliente.entrar(URL, "a@b.test", "x", transporte=servidor.transporte)


def test_a_senha_nao_aparece_no_erro_de_rede():
    def cair(pedido):
        raise httpx.ConnectError("caiu", request=pedido)

    with pytest.raises(ArielForaDoAr) as info:
        cliente.entrar(URL, "a@b.test", "segredo", transporte=httpx.MockTransport(cair))

    assert info.value.__cause__ is None and "segredo" not in repr(info.value)


def test_busca_traduz_so_o_que_o_horatio_usa():
    servidor = Servidor(embarques=httpx.Response(200, json=[EMBARQUE]))

    [embarque] = ariel(servidor).buscar(nota=1001)

    assert (embarque.id, embarque.chave_cte, str(embarque.previsao)) == (7, "1" * 44, "2026-12-22")
    assert servidor.pedidos[0].url.query == b"nota=1001"


def test_rastreio_e_cotacao():
    linha = {
        "situacao": {"estado": "EM_TRANSITO", "atraso": True, "avaria": False, "emRevisao": False},
        "ocorrencias": [{"codigo": 1, "em": "2026-12-15T07:30:00", "descricao": None}],
    }
    cotacao = {
        "id": "c1",
        "criadaEm": "2026-12-24T12:00:00.123456Z",
        "opcoes": [{"transportadora": "Aurora", "totalCentavos": 55000, "prazoDiasUteis": 5}],
    }
    servidor = Servidor(
        embarques=httpx.Response(200, json=linha), cotacoes=httpx.Response(201, json=cotacao)
    )

    rastreio = ariel(servidor).rastrear(Embarque(7, "1" * 44, None))
    assert (rastreio.estado, rastreio.atraso, rastreio.ocorrencias[0].descricao) == (
        "EM_TRANSITO",
        True,
        "",
    )
    assert ariel(servidor).cotar(PEDIDO).opcoes[0].total_centavos == 55000
    assert json.loads(servidor.pedidos[-1].content)["valorNotaCentavos"] == 1_000_000


@pytest.mark.parametrize(
    ("resposta", "erro"),
    [
        (httpx.Response(401), SessaoDoArielVencida),
        (httpx.Response(400, json={"detail": "UF inválida"}), ArielRecusou),
        (httpx.Response(302, headers={"location": "http://outro.test"}), ArielForaDoAr),
        (httpx.Response(200, text="<html>"), ArielForaDoAr),
        (httpx.Response(200, json={"id": "c1"}), ArielForaDoAr),
    ],
)
def test_resposta_ruim_vira_erro_do_dominio(resposta, erro):
    with pytest.raises(erro):
        ariel(Servidor(cotacoes=resposta)).cotar(PEDIDO)


def test_sair_de_uma_sessao_que_ja_acabou_nao_e_erro():
    cliente.sair(URL, "velho", transporte=Servidor(logout=httpx.Response(500)).transporte)
