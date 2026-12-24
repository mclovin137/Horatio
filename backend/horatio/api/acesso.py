"""Rotas do login: entrar, sair e quem está na sessão.

O usuário e a senha são os do Ariel: a api repassa os dois a ele uma vez, não grava nem registra
a senha, e guarda cifrado o cookie da sessão que o Ariel abriu (ver docs/adr/0017).

O navegador não fala com a api: o frontend repassa cada chamada, guarda o token num cookie
`HttpOnly` dele e o manda aqui como `Authorization: Bearer`, junto com o IP do navegador em
`X-Ip-Do-Cliente` (ver docs/adr/0010-login-com-sessao-e-frontend-como-bff.md).

Só `LOGINS_SIMULTANEOS` logins correm juntos por processo. Quem não consegue a vez em
`ESPERA_PELA_VEZ` segundos recebe 503 sem ter tocado no banco. O banco é usado em passos curtos,
e o Ariel é chamado sem conexão nenhuma na mão: um Ariel lento não esgota o pool.
"""

import asyncio
import math
from collections.abc import Callable
from datetime import datetime

import psycopg
from fastapi import APIRouter, HTTPException, Request, Response
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from horatio.acesso.cofre import Cofre
from horatio.acesso.sessoes import criar_sessao, encerrar_sessao, limpar_expiradas
from horatio.acesso.tentativas import (
    Bloqueado,
    comecar,
    esquecer,
    limpar_antigas,
    marcar_sucesso,
    normalizar,
)
from horatio.api.dependencias import (
    Configuracao,
    IpDoCliente,
    Pool,
    SessaoAtual,
    TokenDaSessao,
)
from horatio.ariel import cliente as ariel_http
from horatio.ariel.falso import entrar_na_demonstracao
from horatio.ariel.tipos import ArielForaDoAr, Papel, SessaoDoArielVencida, UsuarioDoAriel
from horatio.nucleo.config import Config

LOGINS_SIMULTANEOS = 4
ESPERA_PELA_VEZ = 1.0  # segundos
ESPERA_POR_CONEXAO = 2.0  # segundos

router = APIRouter(prefix="/acesso")


class Credenciais(BaseModel):
    email: str = Field(max_length=320)
    senha: str = Field(max_length=1024)


class SessaoAberta(BaseModel):
    token: str
    email: str
    papel: Papel
    expira_em: datetime


class QuemEsta(BaseModel):
    email: str
    papel: Papel
    expira_em: datetime


def nova_vez_do_login() -> asyncio.Semaphore:
    """As vagas de login de um app. Fica no `app.state`, uma por app (e por processo), e não
    no módulo: um semáforo do asyncio se prende ao primeiro laço de eventos que espera nele."""
    return asyncio.Semaphore(LOGINS_SIMULTANEOS)


@router.post("/entrar")
async def entrar(
    corpo: Credenciais, request: Request, pool: Pool, config: Configuracao, ip: IpDoCliente
) -> SessaoAberta:
    """Primeiro a vez. Depois a tentativa entra no banco como falha e a janela é contada com
    ela: com tentativas demais, 429, e a tentativa é apagada. Depois e-mail e senha, com a
    mesma resposta (e o mesmo tempo) para os dois errados. Só o login certo volta ao banco:
    marca o sucesso, abre a sessão e aproveita para limpar o que passou da validade."""
    vez: asyncio.Semaphore = request.app.state.vez_do_login
    try:
        await asyncio.wait_for(vez.acquire(), ESPERA_PELA_VEZ)
    except TimeoutError:
        raise HTTPException(
            status_code=503,
            detail="Muitas tentativas agora. Tente de novo em instantes.",
            headers={"Retry-After": "1"},
        ) from None
    try:
        user_agent = request.headers.get("user-agent", "")[:300]
        cofre: Cofre = request.app.state.cofre
        return await _entrar(
            pool, config, cofre, normalizar(corpo.email), corpo.senha, ip, user_agent
        )
    finally:
        vez.release()


@router.post("/sair", status_code=204)
async def sair(
    request: Request, pool: Pool, config: Configuracao, token: TokenDaSessao
) -> Response:
    """Encerra a sessão do Bearer, aqui e no Ariel. Sem Bearer, ou com a sessão já encerrada,
    também é 204: sair duas vezes não é erro."""
    if token:
        cifrado = await _no_banco(pool, encerrar_sessao, token)
        cookie = request.app.state.cofre.abrir(cifrado) if cifrado else None
        if cookie and not config.modelos_falsos:
            await run_in_threadpool(ariel_http.sair, config.ariel_url, cookie)
    return Response(status_code=204)


@router.get("/eu")
async def eu(sessao: SessaoAtual) -> QuemEsta:
    return QuemEsta(email=sessao.email, papel=sessao.papel, expira_em=sessao.expira_em)


async def _entrar(
    pool: ConnectionPool,
    config: Config,
    cofre: Cofre,
    email: str,
    senha: str,
    ip: str,
    user_agent: str,
) -> SessaoAberta:
    try:
        tentativa = await _no_banco(pool, comecar, email, ip)
    except Bloqueado as bloqueado:
        raise HTTPException(
            status_code=429,
            detail=f"Muitas tentativas. Tente de novo em {_minutos(bloqueado.segundos)}.",
            headers={"Retry-After": str(bloqueado.segundos)},
        ) from None
    try:
        cookie, usuario = await run_in_threadpool(_entrar_no_ariel, config, email, senha)
    except ariel_http.CredenciaisRecusadas:
        raise HTTPException(status_code=401, detail="E-mail ou senha incorretos.") from None
    except ariel_http.LoginsDemais:
        await _no_banco(pool, esquecer, tentativa)
        raise HTTPException(
            status_code=429,
            detail="Muitas tentativas. Tente de novo em 1 minuto.",
            headers={"Retry-After": "60"},
        ) from None
    except (ArielForaDoAr, SessaoDoArielVencida):
        # A senha nem foi conferida: não conta como erro de quem tentou.
        await _no_banco(pool, esquecer, tentativa)
        raise HTTPException(
            status_code=503, detail="O Ariel não respondeu. Tente de novo em instantes."
        ) from None
    token, expira_em = await _no_banco(
        pool, _abrir_sessao, tentativa, usuario, cofre.guardar(cookie), config, ip, user_agent
    )
    return SessaoAberta(token=token, email=usuario.email, papel=usuario.papel, expira_em=expira_em)


def _entrar_no_ariel(config: Config, email: str, senha: str) -> tuple[str, UsuarioDoAriel]:
    if config.modelos_falsos:
        entrou = entrar_na_demonstracao(email, senha)
        if entrou is None:
            raise ariel_http.CredenciaisRecusadas
        return entrou
    return ariel_http.entrar(config.ariel_url, email, senha)


def _abrir_sessao(
    conn: psycopg.Connection,
    tentativa: int,
    usuario: UsuarioDoAriel,
    cookie_cifrado: str,
    config: Config,
    ip: str,
    user_agent: str,
) -> tuple[str, datetime]:
    with conn.transaction():
        marcar_sucesso(conn, tentativa)
        aberta = criar_sessao(
            conn,
            usuario.email,
            usuario.papel,
            cookie_cifrado=cookie_cifrado,
            horas=config.sessao_horas,
            ip=ip,
            user_agent=user_agent,
        )
    limpar_expiradas(conn)
    limpar_antigas(conn)
    return aberta


async def _no_banco[T](pool: ConnectionPool, passo: Callable[..., T], *args, **kwargs) -> T:
    """Roda um passo curto numa thread, com uma conexão pega só para ele e devolvida logo
    depois. Sem conexão livre em `ESPERA_POR_CONEXAO` segundos, o `PoolTimeout` vira 503."""

    def rodar() -> T:
        with pool.connection(timeout=ESPERA_POR_CONEXAO) as conn:
            return passo(conn, *args, **kwargs)

    return await run_in_threadpool(rodar)


def _minutos(segundos: int) -> str:
    minutos = math.ceil(segundos / 60)
    return "1 minuto" if minutos == 1 else f"{minutos} minutos"
