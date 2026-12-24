"""A fila de jobs no Postgres: enfileirar, reservar com SKIP LOCKED e concluir.

Enfileirar também avisa os workers com `NOTIFY fila_de_jobs`, dentro da mesma transação: o
aviso só sai se o job foi gravado, e o worker acorda na hora em vez de esperar a próxima
volta do polling. Os jobs do chat pertencem a uma Conversa e publicam no canal dela; um job
sem Conversa (a amostra ao vivo dos evals) traz o próprio canal. A fila não sabe o que cada
tipo de job faz: quem sabe é o executor que a raiz de composição liga a cada tipo.
"""

from dataclasses import dataclass
from typing import Literal

import psycopg
from psycopg.types.json import Jsonb

from horatio.acesso.sessoes import Sessao
from horatio.conversas.conversas import atualizar_status, gravar_mensagem, titulo_a_partir_de
from horatio.fila.eventos import canal as canal_da_conversa

CANAL_DA_FILA = "fila_de_jobs"
TipoDeJob = Literal["mensagem", "eval", "resposta_do_chamado"]
# Um job em processamento há mais tempo que isso é de um worker que morreu. Uma mensagem volta
# para a fila, até o máximo de tentativas; repetir é seguro porque a mensagem tem id fixo e o
# Chamado é um só por assunto. Uma amostra de eval não é repetida.
MINUTOS_ATE_TENTAR_DE_NOVO = 10
MAXIMO_DE_TENTATIVAS = 3


@dataclass(frozen=True)
class Job:
    """`canal` é onde o worker publica os eventos do job: o da Conversa, para o chat, ou um
    próprio, para jobs sem Conversa."""

    id: int
    tipo: TipoDeJob
    conversa_id: str | None
    message_id: str | None
    payload: dict
    canal: str = ""


def _travar_conversa(conn: psycopg.Connection, conversa_id: str) -> None:
    """Trava a linha da Conversa até o fim da transação. Sem isso, dois enfileiramentos da
    mesma Conversa em conexões concorrentes podem confirmar fora da ordem em que pediram o
    id (ex.: o id 7 commita antes do 6), e a reserva por `anterior.id < f.id` deixa passar
    dois jobs da mesma Conversa juntos. Travando a Conversa primeiro, quem pede o id depois
    também commita depois."""
    conn.execute("SELECT 1 FROM conversas WHERE id = %s FOR UPDATE", (conversa_id,))


MENSAGENS_NA_FILA_POR_USUARIO = 10


class FilaCheia(Exception):
    """O usuário já tem mensagens demais esperando resposta."""


def enfileirar_mensagem(
    conn: psycopg.Connection, conversa_id: str, message_id: str, conteudo: str, sessao: Sessao
) -> bool:
    """Grava a mensagem do Cliente e o job numa transação só. Devolve False quando o
    `message_id` já existia: o reenvio é ignorado sem erro (idempotência). A fila atende por ordem
    de chegada, então quem já tem `MENSAGENS_NA_FILA_POR_USUARIO` esperando recebe `FilaCheia`:
    senão uma pessoa só deixaria as outras sem resposta."""
    with conn.transaction():
        _travar_conversa(conn, conversa_id)
        if gravar_mensagem(conn, conversa_id, "cliente", conteudo, message_id) is None:
            return False
        esperando = conn.execute(
            "SELECT count(*) AS n FROM fila_de_jobs WHERE status IN ('pendente', 'processando') "
            "AND tipo = 'mensagem' AND payload->>'usuario_id' = %s",
            (sessao.email,),
        ).fetchone()["n"]
        if esperando >= MENSAGENS_NA_FILA_POR_USUARIO:
            raise FilaCheia
        conn.execute(
            "INSERT INTO fila_de_jobs (tipo, conversa_id, message_id, payload) "
            "VALUES ('mensagem', %s, %s, %s)",
            (
                conversa_id,
                message_id,
                Jsonb(
                    {
                        "conteudo": conteudo,
                        "usuario_id": sessao.email,
                        "papel": sessao.papel,
                        "sessao_id": sessao.id,
                    }
                ),
            ),
        )
        atualizar_status(conn, conversa_id, "aberta", titulo_se_vazio=titulo_a_partir_de(conteudo))
        _avisar_workers(conn)
    return True


def enfileirar_resposta_do_chamado(
    conn: psycopg.Connection, conversa_id: str, chamado_id: str
) -> None:
    """Leva a resposta de um Atendente à Conversa, depois das mensagens que já estão na fila. Na
    transação de quem chama: sem resposta gravada, não há aviso."""
    with conn.transaction():
        _travar_conversa(conn, conversa_id)
        conn.execute(
            "INSERT INTO fila_de_jobs (tipo, conversa_id, payload) "
            "VALUES ('resposta_do_chamado', %s, %s)",
            (conversa_id, Jsonb({"chamado_id": chamado_id})),
        )
        _avisar_workers(conn)


def enfileirar_sem_conversa(
    conn: psycopg.Connection, *, tipo: TipoDeJob, canal: str, payload: dict
) -> int:
    """Job que não pertence a uma Conversa e publica no `canal` dado. O banco só aceita job
    sem Conversa do tipo `eval` (ver a migração 0004). Dentro de uma transação de quem
    chama, o job e o aviso só valem se ela for confirmada."""
    with conn.transaction():
        linha = conn.execute(
            "INSERT INTO fila_de_jobs (tipo, canal, payload) VALUES (%s, %s, %s) RETURNING id",
            (tipo, canal, Jsonb(payload)),
        ).fetchone()
        _avisar_workers(conn)
    return linha["id"]


_RESERVAR = """
UPDATE fila_de_jobs SET status = 'processando', iniciado_em = now(), tentativas = tentativas + 1
WHERE id = (
    SELECT f.id FROM fila_de_jobs AS f
    WHERE (f.status = 'pendente'
           OR (f.status = 'processando' AND f.tipo <> 'eval'
               AND f.tentativas < %(maximo)s
               AND f.iniciado_em <= now() - make_interval(mins => %(minutos)s)))
      AND NOT EXISTS (
          SELECT 1 FROM fila_de_jobs AS anterior
          WHERE anterior.conversa_id = f.conversa_id AND anterior.id < f.id
            AND (anterior.status = 'pendente'
                 OR (anterior.status = 'processando'
                     AND anterior.iniciado_em > now() - make_interval(mins => %(minutos)s))))
    ORDER BY f.id FOR UPDATE SKIP LOCKED LIMIT 1
)
RETURNING id, tipo, conversa_id::text, message_id, payload, canal
"""


def pegar_proximo_job(conn: psycopg.Connection) -> Job | None:
    """Reserva o job mais antigo que pode rodar, com `FOR UPDATE SKIP LOCKED`: dois workers
    nunca pegam o mesmo e nenhum espera o outro. Além dos pendentes, vale a mensagem presa por
    um worker que morreu.

    Um job só é reservado quando nenhum mais antigo da mesma Conversa está pendente ou em
    processamento, para duas mensagens da mesma Conversa nunca rodarem juntas sobre o mesmo
    thread do LangGraph. Isso também fecha a corrida entre dois workers: enquanto o primeiro
    não confirma a reserva do job mais antigo, o segundo ainda o vê como pendente e pula o
    seguinte. `anterior.id < f.id` só vale como ordem porque `_travar_conversa` garante que os
    ids de uma Conversa são confirmados na mesma ordem em que foram pedidos."""
    limites = {"minutos": MINUTOS_ATE_TENTAR_DE_NOVO, "maximo": MAXIMO_DE_TENTATIVAS}
    with conn.transaction():
        linha = conn.execute(_RESERVAR, limites).fetchone()
    if linha is None:
        return None
    return Job(**{**linha, "canal": linha["canal"] or canal_da_conversa(linha["conversa_id"])})


def concluir_job(conn: psycopg.Connection, job_id: int, erro: str | None = None) -> None:
    conn.execute(
        "UPDATE fila_de_jobs SET status = %s, concluido_em = now(), erro = %s WHERE id = %s",
        ("erro" if erro else "concluido", erro, job_id),
    )


def _avisar_workers(conn: psycopg.Connection) -> None:
    conn.execute(f"NOTIFY {CANAL_DA_FILA}")
