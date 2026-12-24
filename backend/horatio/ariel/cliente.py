"""O adaptador HTTP do Ariel: o único lugar que conhece as rotas, o CSRF e o JSON dele.

O login é o do próprio Ariel, com o usuário e a senha que a pessoa digitou. A senha é repassada
e esquecida; o que fica é o cookie de sessão, guardado cifrado (ver `horatio.acesso.sessoes`).
"""

import logging
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

import httpx

from horatio.ariel.tipos import (
    ArielForaDoAr,
    ArielRecusou,
    Cotacao,
    Embarque,
    Ocorrencia,
    OpcaoDeFrete,
    PedidoDeCotacao,
    Rastreio,
    SessaoDoArielVencida,
    UsuarioDoAriel,
)

log = logging.getLogger(__name__)

COOKIE_DE_SESSAO = "JSESSIONID"
COOKIE_DO_CSRF = "XSRF-TOKEN"
CABECALHO_DO_CSRF = "X-XSRF-TOKEN"
ESPERA = httpx.Timeout(10.0, connect=3.0)


class CredenciaisRecusadas(Exception):
    """E-mail ou senha errados, na resposta do Ariel."""


class LoginsDemais(Exception):
    """O Ariel limitou as tentativas de login."""


def entrar(
    url: str, email: str, senha: str, *, transporte: httpx.BaseTransport | None = None
) -> tuple[str, UsuarioDoAriel]:
    """Faz o login no Ariel. Devolve o cookie da sessão e quem entrou."""
    with _http(url, transporte) as http:
        _csrf(http)
        resposta = _pedir(
            http,
            "POST",
            "/api/login",
            data={"username": email, "password": senha},
            aceitar=(401, 429),
        )
        if resposta.status_code == 401:
            raise CredenciaisRecusadas
        if resposta.status_code == 429:
            raise LoginsDemais
        cookie = http.cookies.get(COOKIE_DE_SESSAO)
        if not cookie:
            raise ArielForaDoAr("login sem cookie de sessão")
    # Outra conexão, com o cookie posto à mão: ele vem como Secure, e o httpx não o devolve a
    # um Ariel sem HTTPS, como o da própria máquina ou o da rede interna.
    with _http(url, transporte, cookie) as http:
        eu = _json(_pedir(http, "GET", "/api/eu"))
        return cookie, _ler(lambda: UsuarioDoAriel(eu["email"], eu["papel"]))


def sair(url: str, cookie: str, *, transporte: httpx.BaseTransport | None = None) -> None:
    """Encerra a sessão no Ariel. Se ela já acabou, ou se o Ariel não responde, não é erro: a do
    Horatio termina de qualquer jeito."""
    try:
        with _http(url, transporte, cookie) as http:
            _csrf(http)
            _pedir(http, "POST", "/api/logout")
    except (ArielForaDoAr, ArielRecusou, SessaoDoArielVencida):
        log.warning("a sessão no Ariel não foi encerrada; ela vence sozinha")


class ArielHttp:
    """O Ariel na sessão de um usuário. Cada chamada abre e fecha a própria conexão."""

    def __init__(
        self, url: str, cookie: str, *, transporte: httpx.BaseTransport | None = None
    ) -> None:
        self._url = url
        self._cookie = cookie
        self._transporte = transporte

    def embarques(self, limite: int = 5) -> list[Embarque]:
        with self._abrir() as http:
            return _embarques(_pedir(http, "GET", "/api/embarques"))[:limite]

    def buscar(self, *, chave_cte: str | None = None, nota: int | None = None) -> list[Embarque]:
        filtro = {"chaveCte": chave_cte} if chave_cte is not None else {"nota": nota}
        with self._abrir() as http:
            return _embarques(_pedir(http, "GET", "/api/embarques/busca", params=filtro))

    def rastrear(self, embarque: Embarque) -> Rastreio:
        with self._abrir() as http:
            linha = _json(_pedir(http, "GET", f"/api/embarques/{embarque.id}/linha-do-tempo"))
        return _ler(
            lambda: Rastreio(
                embarque=embarque,
                estado=str(linha["situacao"]["estado"]),
                atraso=bool(linha["situacao"]["atraso"]),
                avaria=bool(linha["situacao"]["avaria"]),
                ocorrencias=tuple(
                    Ocorrencia(
                        int(o["codigo"]), datetime.fromisoformat(o["em"]), o.get("descricao") or ""
                    )
                    for o in linha["ocorrencias"]
                ),
            )
        )

    def cotar(self, pedido: PedidoDeCotacao) -> Cotacao:
        corpo = {
            "ufOrigem": pedido.origem,
            "ufDestino": pedido.destino,
            "pesoKg": pedido.peso_kg,
            "cubagemDm3": pedido.cubagem_dm3,
            "valorNotaCentavos": pedido.valor_da_nota_centavos,
        }
        with self._abrir() as http:
            _csrf(http)
            cotacao = _json(_pedir(http, "POST", "/api/cotacoes", json=corpo))
        return _ler(
            lambda: Cotacao(
                id=str(cotacao["id"]),
                opcoes=tuple(
                    OpcaoDeFrete(o["transportadora"], int(o["totalCentavos"]), o["prazoDiasUteis"])
                    for o in cotacao["opcoes"]
                ),
                criada_em=datetime.fromisoformat(cotacao["criadaEm"]),
            )
        )

    def _abrir(self) -> httpx.Client:
        return _http(self._url, self._transporte, self._cookie)


def _http(
    url: str, transporte: httpx.BaseTransport | None, cookie: str | None = None
) -> httpx.Client:
    # Sem seguir redirecionamento: o cookie da sessão não pode ir para outro endereço.
    http = httpx.Client(base_url=url, timeout=ESPERA, transport=transporte, follow_redirects=False)
    if cookie:
        # Sem domínio: com "localhost", o Python guarda "localhost.local" e nunca devolve o cookie.
        http.cookies.set(COOKIE_DE_SESSAO, cookie)
    return http


def _csrf(http: httpx.Client) -> None:
    _pedir(http, "GET", "/api/csrf")
    http.headers[CABECALHO_DO_CSRF] = http.cookies.get(COOKIE_DO_CSRF) or ""


def _pedir(
    http: httpx.Client, metodo: str, caminho: str, *, aceitar: tuple[int, ...] = (), **opcoes: Any
) -> httpx.Response:
    try:
        resposta = http.request(metodo, caminho, **opcoes)
    except httpx.HTTPError as exc:
        # `from None`: a exceção do httpx leva a requisição, que no login tem a senha.
        raise ArielForaDoAr(type(exc).__name__) from None
    if resposta.is_success or resposta.status_code in aceitar:
        return resposta
    if resposta.status_code == 401:
        raise SessaoDoArielVencida
    if resposta.status_code in (400, 404, 409, 422):
        raise ArielRecusou(_motivo(resposta))
    raise ArielForaDoAr(f"{caminho} respondeu {resposta.status_code}")


def _motivo(resposta: httpx.Response) -> str:
    try:
        detalhe = resposta.json().get("detail")
    except (ValueError, AttributeError):
        detalhe = None
    return str(detalhe)[:300] if detalhe else "o Ariel não aceitou o pedido"


def _json(resposta: httpx.Response) -> Any:
    try:
        return resposta.json()
    except ValueError:
        raise ArielForaDoAr("resposta que não é JSON") from None


def _ler[T](montar: Callable[[], T]) -> T:
    try:
        return montar()
    except (KeyError, TypeError, ValueError) as exc:
        raise ArielForaDoAr(f"resposta fora do contrato ({type(exc).__name__})") from exc


def _embarques(resposta: httpx.Response) -> list[Embarque]:
    linhas = _json(resposta)
    return _ler(
        lambda: [
            Embarque(
                int(e["id"]),
                e["chaveCte"] or "",
                date.fromisoformat(e["previsao"]) if e.get("previsao") else None,
            )
            for e in linhas
        ]
    )
