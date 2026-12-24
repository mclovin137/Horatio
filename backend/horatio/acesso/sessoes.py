"""Sessões de login no Postgres.

O token vai para quem entrou e nunca é gravado: a tabela guarda só o sha256 dele, que é o id
da sessão. O sha256 basta, sem sal nem custo, porque o token tem 256 bits aleatórios e não há o
que adivinhar. Junto vai o cookie da sessão no Ariel, cifrado (ver `horatio.acesso.cofre`): é com
ele que as Ações consultam o Ariel em nome de quem perguntou.
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime

import psycopg
from psycopg_pool import ConnectionPool

from horatio.acesso.cofre import Cofre
from horatio.ariel.cliente import ArielHttp
from horatio.ariel.tipos import Ariel, Papel, SessaoDoArielVencida


@dataclass(frozen=True)
class Sessao:
    id: str
    email: str
    papel: Papel
    criada_em: datetime
    expira_em: datetime


def criar_sessao(
    conn: psycopg.Connection,
    email: str,
    papel: Papel,
    *,
    cookie_cifrado: str,
    horas: int,
    ip: str,
    user_agent: str,
) -> tuple[str, datetime]:
    """Abre uma sessão de `horas` horas. Devolve o token e quando ele expira."""
    token = secrets.token_urlsafe(32)
    linha = conn.execute(
        "INSERT INTO sessoes (id, email, papel, ariel_cookie, expira_em, ip, user_agent) "
        "VALUES (%s, %s, %s, %s, now() + make_interval(hours => %s), %s, %s) RETURNING expira_em",
        (_id(token), email, papel, cookie_cifrado, horas, ip, user_agent),
    ).fetchone()
    return token, linha["expira_em"]


def sessao_valida(conn: psycopg.Connection, token: str) -> Sessao | None:
    if not token:
        return None
    linha = conn.execute(
        "SELECT id, email, papel, criada_em, expira_em FROM sessoes "
        "WHERE id = %s AND expira_em > now()",
        (_id(token),),
    ).fetchone()
    return Sessao(**linha) if linha else None


def encerrar_sessao(conn: psycopg.Connection, token: str) -> str | None:
    """Apaga a sessão e devolve o cookie cifrado do Ariel, para encerrá-lo lá também. Sessão que
    já não existe não é erro."""
    linha = conn.execute(
        "DELETE FROM sessoes WHERE id = %s RETURNING ariel_cookie", (_id(token),)
    ).fetchone()
    return linha["ariel_cookie"] if linha else None


def limpar_expiradas(conn: psycopg.Connection) -> int:
    return conn.execute("DELETE FROM sessoes WHERE expira_em <= now()").rowcount


class ArielDaSessao:
    """Abre o Ariel com o cookie da sessão dada. Sem sessão válida, ninguém consulta nada."""

    def __init__(self, pool: ConnectionPool, cofre: Cofre, url: str) -> None:
        self._pool = pool
        self._cofre = cofre
        self._url = url

    def __call__(self, sessao_id: str) -> Ariel:
        with self._pool.connection() as conn:
            linha = conn.execute(
                "SELECT ariel_cookie FROM sessoes WHERE id = %s AND expira_em > now()",
                (sessao_id,),
            ).fetchone()
        cookie = self._cofre.abrir(linha["ariel_cookie"]) if linha else None
        if cookie is None:
            raise SessaoDoArielVencida
        return ArielHttp(self._url, cookie)


def _id(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
