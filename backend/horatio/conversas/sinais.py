"""O que aconteceu em cada resposta, para medir o chatbot em uso: nota do Cliente, reprovações,
bloqueios, busca, cache e tempo. Nenhum texto da Conversa entra aqui.

Quem junta os sinais é o executor do grafo; o worker grava depois da mensagem, e uma falha aqui
não derruba a resposta.
"""

from typing import Any

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

COLUNAS = (
    "intencao",
    "desfecho",
    "bloqueio",
    "escalada_por",
    "reprovacoes",
    "motivo_da_reprovacao",
    "acoes",
    "trechos",
    "documentos",
    "melhor_nota",
    "buscas",
    "acertos_do_cache",
    "duracao_ms",
    "primeiro_token_ms",
    "tokens_entrada",
    "tokens_saida",
    "versoes",
)


def gravar_sinais(
    conn: psycopg.Connection, mensagem_id: str, turno: str, sinais: dict[str, Any]
) -> None:
    valores = [Jsonb(sinais.get(c, {})) if c == "versoes" else sinais[c] for c in COLUNAS]
    conn.execute(
        sql.SQL("INSERT INTO sinais_do_turno (mensagem_id, turno, {}) VALUES (%s, %s, {})").format(
            sql.SQL(", ").join(map(sql.Identifier, COLUNAS)),
            sql.SQL(", ").join([sql.Placeholder()] * len(COLUNAS)),
        ),
        (mensagem_id, turno, *valores),
    )


def gravar_detalhes(conn: psycopg.Connection, mensagem_id: str, detalhes: dict[str, Any]) -> None:
    conn.execute(
        "INSERT INTO detalhes_do_turno (mensagem_id, trechos, chamadas) VALUES (%s, %s, %s)",
        (mensagem_id, Jsonb(detalhes.get("trechos", [])), Jsonb(detalhes.get("chamadas", []))),
    )


def dar_nota(
    conn: psycopg.Connection, conversa_id: str, mensagem_id: str, ajudou: bool | None
) -> bool:
    """Grava, troca ou retira (None) a nota. False se a resposta não é desta Conversa ou não
    recebe nota."""
    cursor = conn.execute(
        "UPDATE sinais_do_turno s SET ajudou = %s FROM mensagens m "
        "WHERE m.id = s.mensagem_id AND s.mensagem_id = %s AND m.conversa_id = %s",
        (ajudou, mensagem_id, conversa_id),
    )
    return cursor.rowcount == 1


def numeros(conn: psycopg.Connection, dias: int) -> dict[str, Any]:
    """O resumo dos últimos `dias`."""
    return conn.execute(
        """
        SELECT count(*) AS respostas,
               count(ajudou) AS com_nota,
               count(*) FILTER (WHERE ajudou) AS ajudaram,
               count(*) FILTER (WHERE reprovacoes > 0) AS reprovadas,
               count(*) FILTER (WHERE escalada_por = 'guardrail_saida') AS seguradas,
               count(*) FILTER (WHERE bloqueio IS NOT NULL) AS barradas,
               coalesce(sum(buscas), 0)::int AS buscas,
               coalesce(sum(acertos_do_cache), 0)::int AS acertos_do_cache,
               (percentile_cont(0.5) WITHIN GROUP (ORDER BY duracao_ms))::int AS mediana_ms,
               (percentile_cont(0.95) WITHIN GROUP (ORDER BY duracao_ms))::int AS p95_ms,
               (percentile_cont(0.95) WITHIN GROUP (ORDER BY primeiro_token_ms))::int
                   AS p95_primeiro_token_ms,
               coalesce(sum(tokens_entrada), 0)::int AS tokens_entrada,
               coalesce(sum(tokens_saida), 0)::int AS tokens_saida,
               (SELECT count(*) FROM fila_de_jobs WHERE tipo = 'mensagem' AND status = 'erro'
                AND criado_em > now() - make_interval(days => %(dias)s)) AS erros
        FROM sinais_do_turno WHERE criado_em > now() - make_interval(days => %(dias)s)
        """,
        {"dias": dias},
    ).fetchone()
