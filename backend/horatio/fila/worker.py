"""O worker: reserva um job, roda o executor e publica cada evento no canal do job.

A mensagem final é gravada ANTES do NOTIFY, para que quem receber o evento já encontre o dado
no banco. Sem job, o worker dorme em `LISTEN fila_de_jobs` e
acorda assim que a API enfileira algo (ou a cada `intervalo`, por garantia).
"""

import logging
import threading
import time
import traceback
from collections.abc import Callable

import psycopg

from horatio.conversas.conversas import StatusDaConversa, atualizar_status, gravar_mensagem
from horatio.conversas.revisao import apagar_vencidas, guardar_reprovada
from horatio.conversas.sinais import gravar_detalhes, gravar_sinais
from horatio.fila.eventos import Evento, publicar
from horatio.fila.executor import Executor
from horatio.fila.fila import CANAL_DA_FILA, Job, concluir_job, pegar_proximo_job
from horatio.nucleo.banco import conectar

log = logging.getLogger(__name__)

# Faz uma parte da limpeza e devolve True se ainda houver o que fazer.
Manutencao = Callable[[psycopg.Connection], bool]
INTERVALO_DA_MANUTENCAO = 3600.0  # segundos

FALHA_NO_CHAT = "Não consegui responder agora. Envie a mensagem de novo em instantes."

STATUS_POR_DESFECHO: dict[str | None, StatusDaConversa] = {
    "Resolvida": "resolvida",
    "Escalada": "escalada",
}


def processar_um_job(conn: psycopg.Connection, executor: Executor) -> bool:
    """Processa no máximo um job numa conexão em autocommit. False quando a fila está vazia."""
    job = pegar_proximo_job(conn)
    if job is None:
        return False
    onde = f"da Conversa {job.conversa_id}" if job.conversa_id else f"no canal {job.canal}"
    log.info("job %s (%s) %s", job.id, job.tipo, onde)
    try:
        for evento in executor.executar(job):
            publicar(conn, job.canal, _persistir(conn, job, evento))
    except Exception as exc:  # noqa: BLE001 - qualquer falha vira erro do job, não do worker
        erro = "".join(traceback.format_exception_only(exc)).strip()
        log.exception("job %s falhou", job.id)
        concluir_job(conn, job.id, erro=erro)
        # O Cliente não vê o erro técnico, que fica no log e no job; quem roda um eval, sim.
        mensagem = FALHA_NO_CHAT if job.conversa_id else erro
        publicar(conn, job.canal, Evento(tipo="error", dados={"mensagem": mensagem}))
    else:
        concluir_job(conn, job.id)
    return True


def rodar_worker(
    conn_string: str,
    executor: Executor,
    *,
    uma_vez: bool = False,
    intervalo: float = 5.0,
    parar: threading.Event | None = None,
    manutencao: Manutencao | None = None,
) -> None:
    """Loop do worker. Com `uma_vez`, esvazia a fila e volta; com `parar`, encerra assim que
    o evento for sinalizado (no máximo `intervalo` segundos depois). A `manutencao` roda ao
    começar e de hora em hora, aos poucos e só com a fila vazia, para não atrasar ninguém."""
    proxima_manutencao = time.monotonic()
    with conectar(conn_string, autocommit=True) as conn:
        conn.execute(f"LISTEN {CANAL_DA_FILA}")
        while parar is None or not parar.is_set():
            if processar_um_job(conn, executor):
                continue
            if uma_vez:
                return
            if manutencao and time.monotonic() >= proxima_manutencao:
                if _manter(conn, manutencao):
                    continue
                proxima_manutencao = time.monotonic() + INTERVALO_DA_MANUTENCAO
            for _ in conn.notifies(timeout=intervalo, stop_after=1):
                pass


def _manter(conn: psycopg.Connection, manutencao: Manutencao) -> bool:
    try:
        return manutencao(conn)
    except Exception:  # noqa: BLE001 - a limpeza tenta de novo na próxima hora
        log.exception("manutenção falhou")
        return False


def _persistir(conn: psycopg.Connection, job: Job, evento: Evento) -> Evento:
    """Grava o que o evento exige e devolve o evento pronto para publicar."""
    dados = evento.dados
    if evento.tipo == "message_done":
        if dados.get("avulsa"):
            return _persistir_avulsa(conn, job, evento)
        # Os sinais dizem qual guardrail barrou: ficam no banco e não seguem para o navegador.
        dados = dict(dados)
        sinais, reprovada = dados.pop("sinais", None), dados.pop("reprovada", "")
        detalhes = dados.pop("detalhes", None)
        with conn.transaction():
            mensagem_id = gravar_mensagem(conn, job.conversa_id, "assistente", dados["conteudo"])
            status = STATUS_POR_DESFECHO.get(dados.get("desfecho"), "aberta")
            atualizar_status(conn, job.conversa_id, status)
        avaliavel = _coletar(conn, job, mensagem_id, sinais, reprovada, detalhes)
        dados |= {"mensagem_id": mensagem_id, "avaliavel": avaliavel}
        return evento.model_copy(update={"dados": dados})
    return evento


def _coletar(
    conn: psycopg.Connection,
    job: Job,
    mensagem_id: str,
    sinais: dict | None,
    reprovada: str,
    detalhes: dict | None,
) -> bool:
    """Grava os sinais do turno e diz se a resposta aceita nota. Medir nunca custa a resposta."""
    if sinais is None:
        return False
    try:
        with conn.transaction():
            gravar_sinais(conn, mensagem_id, job.message_id or "", sinais)
            if detalhes:
                gravar_detalhes(conn, mensagem_id, detalhes)
            if reprovada.strip():
                guardar_reprovada(conn, mensagem_id, reprovada)
            apagar_vencidas(conn)
    except Exception:  # noqa: BLE001
        log.exception("sinais do job %s não foram gravados", job.id)
        return False
    return True


def _persistir_avulsa(conn: psycopg.Connection, job: Job, evento: Evento) -> Evento:
    """Uma mensagem fora de turno não muda o status da Conversa. O `message_id` fixo impede que
    ela apareça duas vezes se o job rodar de novo."""
    dados = dict(evento.dados)
    message_id = dados.pop("message_id")
    with conn.transaction():
        gravar_mensagem(conn, job.conversa_id, "assistente", dados["conteudo"], message_id)
        linha = conn.execute(
            "SELECT id::text FROM mensagens WHERE message_id = %s", (message_id,)
        ).fetchone()
        conn.execute("UPDATE conversas SET atualizada_em = now() WHERE id = %s", (job.conversa_id,))
    return evento.model_copy(update={"dados": {**dados, "mensagem_id": linha["id"]}})
