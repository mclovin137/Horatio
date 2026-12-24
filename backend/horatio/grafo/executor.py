"""Roda o grafo para um job da fila e traduz o que sai nos eventos do stream.

`messages` vira `token` (só o texto escrito pelo gerador e pelo agente), `custom` vira
`tool_call` e `updates` vira uma `etapa` por nó (os bastidores do turno). O fim do turno vira
`message_done`. Uma exceção
sobe para o worker, que marca o job com erro e publica `error`.

Streaming e Guardrail de saída puxam para lados opostos: o texto nasce antes de ser julgado.
Com `tokens_antes_do_guardrail`, o Cliente vê a resposta sendo escrita, e o front apaga o
rascunho se ela for reprovada; sem ele, os tokens esperam a aprovação e saem de uma vez, e
nenhum texto reprovado chega ao navegador.
"""

import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, nullcontext
from typing import Any

from langchain_core.callbacks import UsageMetadataCallbackHandler
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    ToolMessage,
)
from langgraph.graph.state import CompiledStateGraph

from horatio.fila.eventos import Evento
from horatio.fila.fila import Job
from horatio.grafo.estado import EstadoDaConversa
from horatio.grafo.nos import GUARDRAIL_FORA_DO_AR
from horatio.nucleo.mensagens import mensagens_do_turno
from horatio.observabilidade.langfuse import Observabilidade

# Quantas perguntas o cache da busca respondeu e quantas buscas foram feitas, desde o início.
ContagemDoCache = Callable[[], tuple[int, int]]

NOS_QUE_ESCREVEM = frozenset({"gerar_resposta", "agente"})


class ExecutorDoGrafo:
    def __init__(
        self,
        grafo: CompiledStateGraph,
        *,
        observabilidade: Observabilidade | None = None,
        tokens_antes_do_guardrail: bool = False,
        bastidores: bool = True,
        coletar_sinais: bool = False,
        contagem_do_cache: ContagemDoCache | None = None,
        versoes: Callable[[], dict[str, str]] | None = None,
    ) -> None:
        self.grafo = grafo
        self.observabilidade = observabilidade
        self.tokens_antes_do_guardrail = tokens_antes_do_guardrail
        self.bastidores = bastidores
        self.coletar_sinais = coletar_sinais
        self.contagem_do_cache = contagem_do_cache
        self.versoes = versoes

    @staticmethod
    def entrada_do_job(job: Job) -> dict[str, Any]:
        """O id da mensagem é o do turno: se o job rodar de novo, a mensagem não se repete no
        histórico."""
        return {
            "messages": [HumanMessage(job.payload["conteudo"], id=job.message_id)],
            "usuario_id": job.payload.get("usuario_id", ""),
            "papel": job.payload.get("papel", "CLIENTE"),
            "sessao_id": job.payload.get("sessao_id", ""),
            "conversa_id": job.conversa_id,
            "turno": job.message_id or "",
        }

    def executar(self, job: Job) -> Iterator[Evento]:
        usuario_id = job.payload.get("usuario_id", "")
        contador = UsageMetadataCallbackHandler()
        config = self._config(job.conversa_id, usuario_id, contador)
        # Os passos explicam a decisão a quem é da equipe, e ensinariam quem quer burlar.
        bastidores = self.bastidores and job.payload.get("papel") == "OPERADOR"
        obs = self.observabilidade
        contexto = obs.contexto_da_conversa(job.conversa_id, usuario_id) if obs else nullcontext()

        inicio, cache_antes = time.perf_counter(), self._contagem()
        rascunho: list[Evento] = []
        primeiro_token_ms: int | None = None
        with contexto, ExitStack() as tags:
            fluxo = self.grafo.stream(
                self.entrada_do_job(job), config, stream_mode=["messages", "custom", "updates"]
            )
            for modo, pedaco in fluxo:
                if modo == "messages":
                    if token := _token(*pedaco):
                        if primeiro_token_ms is None:
                            primeiro_token_ms = round((time.perf_counter() - inicio) * 1000)
                        if self.tokens_antes_do_guardrail:
                            yield token
                        else:
                            rascunho.append(token)
                elif modo == "custom" and pedaco.get("tipo") == "tool_call":
                    yield Evento(
                        tipo="tool_call",
                        dados={"nome": pedaco["nome"], "args": pedaco.get("args", {})},
                    )
                elif modo == "updates":
                    for no, atualizacao in pedaco.items():
                        etapa = descrever_etapa(no, atualizacao)
                        if bastidores:
                            yield Evento(tipo="etapa", dados=etapa)
                        elif self.tokens_antes_do_guardrail and etapa["alerta"]:
                            # A tela precisa apagar o rascunho, mas não saber por quê.
                            yield Evento(tipo="etapa", dados={**etapa, "detalhe": None})
                        if _pediu_acao(no, atualizacao):
                            # O que o modelo escreveu junto com o pedido de Ação não vai ao
                            # Guardrail de saída: não pode sair com a resposta aprovada depois.
                            rascunho.clear()
                        if no == "guardrail_saida":
                            if not etapa["alerta"]:
                                yield from rascunho
                            rascunho.clear()
                        if obs and (tag := _tag_do_no(no, atualizacao)):
                            tags.enter_context(obs.marcar(tags=[tag]))
        estado = self.grafo.get_state(config).values
        final = _resposta_final(estado)
        if self.coletar_sinais:
            final.dados["sinais"] = {
                **sinais_do_estado(estado),
                **_uso_do_cache(cache_antes, self._contagem()),
                "primeiro_token_ms": primeiro_token_ms,
                **_tokens(contador),
                "versoes": self.versoes() if self.versoes else {},
                "duracao_ms": round((time.perf_counter() - inicio) * 1000),
            }
            final.dados["detalhes"] = detalhes_do_estado(estado)
            # O texto vai à parte, porque os sinais não têm texto nenhum.
            if estado.get("escalada_por") == "guardrail_saida":
                final.dados["reprovada"] = estado.get("resposta_candidata") or ""
        yield final

    def _contagem(self) -> tuple[int, int] | None:
        return self.contagem_do_cache() if self.contagem_do_cache else None

    def _config(
        self, conversa_id: str, usuario_id: str, contador: UsageMetadataCallbackHandler
    ) -> dict[str, Any]:
        config: dict[str, Any] = {
            "configurable": {"thread_id": conversa_id, "usuario_id": usuario_id}
        }
        callback = self.observabilidade.callback() if self.observabilidade else None
        config["callbacks"] = [contador, *([callback] if callback else [])]
        return config


def _resposta_final(estado: dict[str, Any]) -> Evento:
    ultima = next(
        (m for m in reversed(estado.get("messages", [])) if isinstance(m, AIMessage)), None
    )
    return Evento(
        tipo="message_done",
        dados={
            "conteudo": str(ultima.content) if ultima else "",
            "desfecho": estado.get("desfecho"),
        },
    )


def sinais_do_estado(estado: EstadoDaConversa) -> dict[str, Any]:
    """O que o turno deixou no estado, sem nenhum texto da Conversa (`conversas/sinais.py`)."""
    acoes = estado.get("acoes_tomadas") or []
    contexto = estado.get("contexto") or []
    motivo = estado.get("motivo_da_reprovacao")
    # `tentativas` conta as correções; a reprovação que leva a desistir não soma nela.
    desistiu = estado.get("escalada_por") == "guardrail_saida" and motivo != GUARDRAIL_FORA_DO_AR
    buscou = estado.get("intencao") == "duvida"
    return {
        "intencao": estado.get("intencao"),
        "desfecho": estado.get("desfecho"),
        "bloqueio": estado.get("bloqueio"),
        "escalada_por": estado.get("escalada_por"),
        "reprovacoes": (estado.get("tentativas") or 0) + desistiu,
        "motivo_da_reprovacao": motivo,
        "acoes": list(acoes),
        "trechos": len(contexto) if buscou else None,
        "documentos": list(dict.fromkeys(c["documento"] for c in contexto)) if buscou else None,
        "melhor_nota": max(
            (c["score"] for c in contexto if c.get("score") is not None), default=None
        ),
    }


def detalhes_do_estado(estado: EstadoDaConversa) -> dict[str, list[dict[str, Any]]]:
    """Os trechos e as Ações do turno, para o painel de validação."""
    turno = mensagens_do_turno(estado.get("messages") or [])
    pedidos = {c["id"]: c for m in turno if isinstance(m, AIMessage) for c in m.tool_calls}
    return {
        "trechos": [
            {
                "documento": c["documento"],
                "indice": c["indice"],
                "texto": c["texto"],
                "nota": c.get("score"),
            }
            for c in estado.get("contexto") or []
        ],
        "chamadas": [
            {
                "nome": m.name,
                "args": (pedidos.get(m.tool_call_id) or {}).get("args", {}),
                "resultado": str(m.content),
            }
            for m in turno
            if isinstance(m, ToolMessage)
        ],
    }


def _tokens(contador: UsageMetadataCallbackHandler) -> dict[str, int | None]:
    usos = contador.usage_metadata.values()
    if not usos:  # um modelo que não informa o consumo não é um modelo que gastou zero
        return {"tokens_entrada": None, "tokens_saida": None}
    return {
        "tokens_entrada": sum(u["input_tokens"] for u in usos),
        "tokens_saida": sum(u["output_tokens"] for u in usos),
    }


def _uso_do_cache(
    antes: tuple[int, int] | None, depois: tuple[int, int] | None
) -> dict[str, int | None]:
    if antes is None or depois is None:
        return {"acertos_do_cache": None, "buscas": None}
    return {"acertos_do_cache": depois[0] - antes[0], "buscas": depois[1] - antes[1]}


def _pediu_acao(no: str, atualizacao: Any) -> bool:
    mensagens = (atualizacao or {}).get("messages") or []
    return no == "agente" and any(isinstance(m, AIMessage) and m.tool_calls for m in mensagens)


def _token(mensagem: BaseMessage, metadata: dict) -> Evento | None:
    """Só o texto que o modelo escreve para o Cliente vira token (tool calls não)."""
    if (
        metadata.get("langgraph_node") in NOS_QUE_ESCREVEM
        and isinstance(mensagem, AIMessageChunk)
        and mensagem.content
        and not mensagem.tool_call_chunks
    ):
        return Evento(tipo="token", dados={"texto": str(mensagem.content)})
    return None


def descrever_etapa(no: str, atualizacao: Any) -> dict[str, Any]:
    """Uma linha legível sobre o que o nó decidiu, para os bastidores do chat."""
    atualizacao = atualizacao if isinstance(atualizacao, dict) else {}
    detalhe, alerta = _DESCRICOES.get(no, _sem_detalhe)(atualizacao)
    return {"no": no, "detalhe": detalhe, "alerta": alerta}


def _sem_detalhe(_: dict) -> tuple[str | None, bool]:
    return None, False


def _carregar_memoria(a: dict) -> tuple[str, bool]:
    memorias = a.get("memorias") or {}
    procedural = " e instruções da equipe" if memorias.get("procedural") else ""
    return f"{len(memorias.get('episodica', []))} atendimento(s) anterior(es){procedural}", False


def _guardrail_entrada(a: dict) -> tuple[str, bool]:
    if a.get("bloqueio"):
        return f"bloqueou: {a['bloqueio']}", True
    if a.get("mensagem_sensivel"):
        return "passou, com dado sensível protegido", True
    return "passou", False


def _recuperar_contexto(a: dict) -> tuple[str, bool]:
    documentos = dict.fromkeys(c.get("documento", "").removesuffix(".md") for c in a["contexto"])
    return f"{len(a['contexto'])} trecho(s): {', '.join(documentos) or 'nenhum'}", False


def _agente(a: dict) -> tuple[str | None, bool]:
    mensagens = a.get("messages") or []
    pedidas = [c["name"] for m in mensagens if isinstance(m, AIMessage) for c in m.tool_calls]
    if pedidas:
        return f"pediu: {', '.join(pedidas)}", False
    executadas = [m.name for m in mensagens if isinstance(m, ToolMessage)]
    if executadas:
        return f"executou: {', '.join(executadas)}", False
    return ("resposta candidata escrita", False) if a.get("resposta_candidata") else (None, False)


def _guardrail_saida(a: dict) -> tuple[str, bool]:
    if a.get("escalada_por"):
        return f"reprovada de novo ({a.get('motivo_da_reprovacao')}): escala", True
    if a.get("critica"):
        return f"reprovada ({a.get('motivo_da_reprovacao')}): volta para corrigir", True
    return "aprovada", False


def _salvar_memoria(a: dict) -> tuple[str | None, bool]:
    return ("conversa resumida" if a.get("resumo") else None), False


_DESCRICOES = {
    "carregar_memoria": _carregar_memoria,
    "guardrail_entrada": _guardrail_entrada,
    "roteador": lambda a: (a.get("intencao"), False),
    "recuperar_contexto": _recuperar_contexto,
    "gerar_resposta": lambda a: ("resposta candidata escrita", False),
    "agente": _agente,
    "guardrail_saida": _guardrail_saida,
    "escalar": lambda a: ("conversa com um atendente", True),
    "salvar_memoria": _salvar_memoria,
}


def _tag_do_no(no: str, atualizacao: Any) -> str | None:
    """Tags do trace no Langfuse: intenção, motivo de bloqueio e escalada."""
    if not isinstance(atualizacao, dict):
        return None
    if no == "roteador" and atualizacao.get("intencao"):
        return f"intencao:{atualizacao['intencao']}"
    if no == "guardrail_entrada" and atualizacao.get("bloqueio"):
        return f"bloqueio:{atualizacao['bloqueio']}"
    if no == "escalar":
        return f"escalada:{atualizacao.get('escalada_por')}"
    return None
