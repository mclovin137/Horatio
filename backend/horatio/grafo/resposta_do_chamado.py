"""Leva a resposta de um Atendente à Conversa: ao transcript, à tela e à memória do grafo, para o
agente saber dela na próxima mensagem. O texto é o do Atendente, sem modelo no meio.

O job passa pela fila da Conversa, então nunca roda junto com um turno."""

from collections.abc import Iterator

from langchain_core.messages import AIMessage
from langgraph.graph.state import CompiledStateGraph

from horatio.acoes.chamado import StoreDeChamados
from horatio.fila.eventos import Evento
from horatio.fila.fila import Job

INICIO = "Resposta do atendente ao seu chamado:"


class ExecutorDaResposta:
    def __init__(self, grafo: CompiledStateGraph, chamados: StoreDeChamados) -> None:
        self._grafo = grafo
        self._chamados = chamados

    def executar(self, job: Job) -> Iterator[Evento]:
        chamado = self._chamados.obter(job.payload["chamado_id"])
        if chamado is None or chamado.resposta is None:
            return
        texto = f"{INICIO}\n\n{chamado.resposta}"
        message_id = f"chamado:{chamado.id}"
        self._grafo.update_state(
            {"configurable": {"thread_id": job.conversa_id}},
            {"messages": [AIMessage(texto, id=message_id)]},
            as_node="salvar_memoria",
        )
        yield Evento(
            tipo="message_done",
            dados={"conteudo": texto, "avulsa": True, "message_id": message_id},
        )
