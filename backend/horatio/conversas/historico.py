"""O prazo do histórico do chat: apaga as Conversas paradas há muito tempo.

Sai tudo o que veio da Conversa: mensagens, sinais e revisões, jobs da fila (que guardam o texto),
Chamados, o estado que o modelo lê (checkpoint do LangGraph) e o registro do atendimento na
memória do usuário.

A Conversa que abriu Chamado tem prazo próprio: sem ele, não é apagada.
"""

from dataclasses import dataclass

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver

from horatio.memoria.store import EPISODICA

LOTE = 100

# Um job "processando" há mais de um dia é de um worker que morreu, e não segura a Conversa.
# Fora as que ainda esperam alguma coisa: uma resposta do chatbot ou de um Atendente.
_VENCIDAS = """
    FROM conversas c
    WHERE CASE WHEN EXISTS (SELECT 1 FROM chamados t WHERE t.conversa_id = c.id)
               THEN %(com_chamado)s > 0
                    AND c.atualizada_em < now() - make_interval(days => %(com_chamado)s)
               ELSE %(dias)s > 0
                    AND c.atualizada_em < now() - make_interval(days => %(dias)s) END
      AND NOT EXISTS (SELECT 1 FROM fila_de_jobs f
                      WHERE f.conversa_id = c.id
                        AND (f.status = 'pendente' OR (f.status = 'processando'
                             AND f.iniciado_em > now() - interval '1 day')))
      AND NOT EXISTS (SELECT 1 FROM chamados a
                      WHERE a.conversa_id = c.id AND a.status = 'aberto')
"""


@dataclass(frozen=True)
class Prazos:
    """Dias sem atividade até apagar; 0 não apaga."""

    dias: int
    com_chamado: int = 0


@dataclass(frozen=True)
class Situacao:
    conversas: int
    vencidas: int
    guardadas_por_chamado: int
    """As que já teriam vencido pelo prazo comum, mas têm Chamado."""


def apagar_vencidas(conn: psycopg.Connection, prazos: Prazos, *, lote: int = LOTE) -> int:
    """Apaga até `lote` Conversas, inteiras ou nenhuma. Dois workers não disputam a mesma, e a que
    está recebendo mensagem agora é pulada."""
    with conn.transaction():
        linhas = conn.execute(
            f"SELECT c.id::text {_VENCIDAS} "
            "ORDER BY c.atualizada_em LIMIT %(lote)s FOR UPDATE OF c SKIP LOCKED",
            {**vars(prazos), "lote": lote},
        ).fetchall()
        ids = [linha["id"] for linha in linhas]
        if not ids:
            return 0
        # Antes das mensagens: os sinais e as revisões vão junto com elas, em cascata.
        for tabela in ("fila_de_jobs", "chamados", "mensagens"):
            conn.execute(f"DELETE FROM {tabela} WHERE conversa_id = ANY(%s::uuid[])", (ids,))
        conn.execute(
            "DELETE FROM store WHERE key = ANY(%s) AND prefix LIKE %s", (ids, f"%.{EPISODICA}")
        )
        checkpoints = PostgresSaver(conn)
        for conversa_id in ids:
            checkpoints.delete_thread(conversa_id)
        conn.execute("DELETE FROM conversas WHERE id = ANY(%s::uuid[])", (ids,))
    return len(ids)


def situacao(conn: psycopg.Connection, prazos: Prazos) -> Situacao:
    linha = conn.execute(
        f"""
        SELECT (SELECT count(*) FROM conversas) AS conversas,
               (SELECT count(*) {_VENCIDAS}) AS vencidas,
               (SELECT count(*) FROM conversas c
                WHERE %(dias)s > 0 AND c.atualizada_em < now() - make_interval(days => %(dias)s)
                  AND EXISTS (SELECT 1 FROM chamados t WHERE t.conversa_id = c.id))
               AS guardadas_por_chamado
        """,
        vars(prazos),
    ).fetchone()
    return Situacao(**linha)
