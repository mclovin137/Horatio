"""Fixtures de integração: um banco Postgres novo por teste, migrado do zero, e uma sessão de
login aberta nele.

Os testes daqui pulam quando `DATABASE_URL` não está no ambiente. Cada teste recebe um
banco `horatio_test_<hex>` criado a partir da URL base e apagado ao fim, para que nenhum
teste enxergue o estado deixado por outro.
"""

import os
import secrets
from collections.abc import Iterator
from datetime import UTC, datetime

import psycopg
import pytest
from psycopg import sql
from psycopg_pool import ConnectionPool

from horatio.acesso.cofre import Cofre
from horatio.acesso.sessoes import Sessao, criar_sessao
from horatio.api.app import criar_app
from horatio.ariel.falso import abrir_falso
from horatio.nucleo.banco import criar_pool
from horatio.nucleo.config import Config
from horatio.nucleo.migracao import migrar

pytestmark = pytest.mark.integracao


def _url_base() -> str | None:
    return os.environ.get("DATABASE_URL")


@pytest.fixture(scope="function")
def banco() -> Iterator[str]:
    url = _url_base()
    if not url:
        pytest.skip("DATABASE_URL não definida; teste de integração pulado")

    nome = f"horatio_test_{secrets.token_hex(4)}"
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nome)))

    info = psycopg.conninfo.conninfo_to_dict(url)
    info["dbname"] = nome
    url_teste = psycopg.conninfo.make_conninfo(**info)
    try:
        migrar(url_teste)
        yield url_teste
    finally:
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(nome))
            )


@pytest.fixture
def pool(banco: str) -> Iterator[ConnectionPool]:
    """Pool do banco do teste, fechado antes de o banco ser apagado."""
    pool = criar_pool(banco, tamanho_maximo=4)
    try:
        yield pool
    finally:
        pool.close()


CHAVE = "chave-de-teste-com-mais-de-32-caracteres"


@pytest.fixture
def cofre() -> Cofre:
    return Cofre(CHAVE)


def abrir_sessao(pool: ConnectionPool, email: str, papel: str) -> dict[str, str]:
    """O cabeçalho de uma sessão aberta direto no banco, sem passar pelo login."""
    with pool.connection() as conn:
        token, _ = criar_sessao(
            conn,
            email,
            papel,
            cookie_cifrado=Cofre(CHAVE).guardar("cookie-do-ariel"),
            horas=1,
            ip="127.0.0.1",
            user_agent="pytest",
        )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def sessao(pool: ConnectionPool) -> dict[str, str]:
    """Um operador: entra em todas as telas."""
    return abrir_sessao(pool, "operador@horatio.test", "OPERADOR")


@pytest.fixture
def sessao_do_cliente(pool: ConnectionPool) -> dict[str, str]:
    return abrir_sessao(pool, "c1", "CLIENTE")


def sessao_de(email: str = "c1", papel: str = "CLIENTE") -> Sessao:
    """Quem envia a mensagem, para enfileirar sem passar pela API."""
    agora = datetime.now(UTC)
    return Sessao(id=f"sessao-{email}", email=email, papel=papel, criada_em=agora, expira_em=agora)


def app_de_teste(banco: str, pool: ConnectionPool, *, qdrant=lambda: True, **opcoes):
    """O app com o Ariel de mentira; `ajustes` vai para a Config."""
    config = Config(database_url=banco, **{"modelos_falsos": True, **opcoes.pop("ajustes", {})})
    return criar_app(
        config,
        pool=pool,
        cofre=Cofre(CHAVE),
        abrir_ariel=opcoes.pop("abrir_ariel", abrir_falso),
        verificar_qdrant=qdrant,
        **opcoes,
    )
