"""O Store do LangGraph (em memória nos testes, Postgres em produção) e os namespaces.

Cada usuário tem o próprio namespace, então a leitura de um nunca alcança a memória de outro.
Tudo é lido por chave: não há busca por similaridade, porque nada do que o Cliente contou é
guardado."""

import hashlib

from langgraph.store.memory import InMemoryStore
from langgraph.store.postgres import PostgresStore
from psycopg_pool import ConnectionPool

EPISODICA = "episodica"
PROCEDURAL = "procedural"


def criar_store_em_memoria() -> InMemoryStore:
    return InMemoryStore()


def criar_store_postgres(pool: ConnectionPool) -> PostgresStore:
    """Store sobre o pool; `setup` cria as tabelas (idempotente)."""
    store = PostgresStore(pool)
    store.setup()
    return store


def _chave(usuario_id: str) -> str:
    """O Store não aceita ponto no namespace, e o id é um e-mail."""
    return hashlib.sha256(usuario_id.encode()).hexdigest()


def namespace_episodica(usuario_id: str) -> tuple[str, str]:
    return (_chave(usuario_id), EPISODICA)


def namespace_procedural(usuario_id: str) -> tuple[str, str]:
    return (_chave(usuario_id), PROCEDURAL)
