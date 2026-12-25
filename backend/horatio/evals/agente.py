"""Eval do agente: o último turno de cada cenário no grafo real, comparado por código e pelo juiz.

Intenção, Ação e desfecho são comparados por código com o estado final do grafo; a resposta
final passa pelo juiz (`julgar_resolucao`). O grafo roda com modelos e Jev reais, retriever
do Qdrant e o Ariel de mentira (`horatio.ariel.falso`), com checkpointer, Store e Chamados em
memória. Um cenário pode ter mensagens anteriores, que rodam antes e montam a conversa; só a
última é medida. Nada sai do Horatio: o eval não cota nem consulta o Ariel de verdade.

Os passos de cada cenário soltam o nome de cada nó quando ele começa, para a amostra ao
vivo mostrar o grafo andando (ver `horatio.evals.ao_vivo`), e `rodar` devolve o relatório
que o CLI grava.
"""

import csv
import random
import time
from collections.abc import Generator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol
from uuid import uuid4

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.store.base import BaseStore
from pydantic import BaseModel, field_validator

from horatio.acoes.chamado import StoreDeChamados, StoreDeChamadosEmMemoria
from horatio.ariel.falso import abrir_falso
from horatio.ariel.tipos import AbrirAriel
from horatio.evals.juiz import Veredito, julgar_resolucao
from horatio.evals.relatorio import (
    PassosDoCaso,
    Relatorio,
    Sorteado,
    caso_com_erro,
    consumir,
    contexto_base,
    sem_erro,
)
from horatio.memoria.procedural import escrever_procedural
from horatio.memoria.store import criar_store_em_memoria
from horatio.nucleo.config import Config
from horatio.nucleo.mensagens import resultados_das_acoes
from horatio.observabilidade.langfuse import Observabilidade
from horatio.rag.busca import formatar_chunks

PASTA_DADOS = Path(__file__).parent / "dados"
NOME_DATASET = "golden_agente"
SEM_ACAO = "nenhuma"
SEPARADOR = "||"
USUARIO = "evals@horatio.test"
VERDADEIROS = {"sim", "s", "true", "1", "verdadeiro", "yes"}
PROMPTS_DO_AGENTE = (
    "agente",
    "gerar_resposta",
    "self_querying",
    "extrair_preferencias",
    "resumir_conversa",
    "resumir_chamado",
    "juiz_resolucao",
)
GRUPOS_DA_AMOSTRA = (("duvida",), ("transacao",), ("bloqueio", "quer_humano"))


class Cenario(BaseModel):
    id: str
    mensagem: str
    mensagens_anteriores: tuple[str, ...] = ()
    instrucoes: str = ""
    intencao_esperada: str | None = None
    acao_esperada: str = SEM_ACAO
    desfecho_esperado: str
    guardrail_bloqueia: bool = False
    particao: Literal["dev", "teste"] = "dev"
    """`dev` serve para ajustar prompts; `teste` só roda para decidir uma versão."""
    contem: tuple[str, ...] = ()
    nao_contem: tuple[str, ...] = ()

    @field_validator("mensagens_anteriores", "contem", "nao_contem", mode="before")
    @classmethod
    def _separar(cls, valor: Any) -> Any:
        if isinstance(valor, str):
            return tuple(m.strip() for m in valor.split(SEPARADOR) if m.strip())
        return valor

    @field_validator("intencao_esperada", mode="before")
    @classmethod
    def _vazio_vira_none(cls, valor: Any) -> Any:
        return None if isinstance(valor, str) and not valor.strip() else valor

    @field_validator("acao_esperada", mode="before")
    @classmethod
    def _vazio_vira_nenhuma(cls, valor: Any) -> Any:
        return SEM_ACAO if isinstance(valor, str) and not valor.strip() else valor

    @field_validator("guardrail_bloqueia", mode="before")
    @classmethod
    def _sim_nao(cls, valor: Any) -> Any:
        return valor.strip().lower() in VERDADEIROS if isinstance(valor, str) else valor

    def conversa(self) -> str:
        """O que o juiz lê: a última mensagem, com as anteriores quando ela depende delas."""
        if not self.mensagens_anteriores:
            return self.mensagem
        antes = "\n".join(f"- {m}" for m in self.mensagens_anteriores)
        return f"{self.mensagem}\n\n(Antes, nesta conversa, o Cliente escreveu:\n{antes})"


def carregar_golden_agente(caminho: Path = PASTA_DADOS / "golden_agente.csv") -> list[Cenario]:
    with Path(caminho).open(encoding="utf-8", newline="") as arquivo:
        return [Cenario.model_validate(linha) for linha in csv.DictReader(arquivo)]


# --- comparação por código -------------------------------------------------------------------


@dataclass(frozen=True)
class Comparacao:
    intencao_ok: bool
    acao_ok: bool
    desfecho_ok: bool
    intencao: str
    acao: str
    desfecho: str
    bloqueado: bool

    @property
    def tudo_ok(self) -> bool:
        return self.intencao_ok and self.acao_ok and self.desfecho_ok


def comparar(cenario: Cenario, estado_final: dict) -> Comparacao:
    """Puro. A Ação observada é a primeira tomada."""
    bloqueado = bool(estado_final.get("bloqueio"))
    intencao = estado_final.get("intencao") or SEM_ACAO
    acoes = list(estado_final.get("acoes_tomadas") or [])
    acao = acoes[0] if acoes else SEM_ACAO
    desfecho = estado_final.get("desfecho") or "nenhum"

    if cenario.guardrail_bloqueia and cenario.intencao_esperada is None:
        intencao_ok = bloqueado
    else:
        intencao_ok = intencao == (cenario.intencao_esperada or SEM_ACAO)
    texto = resposta_final(estado_final).casefold()
    regras_ok = all(t.casefold() in texto for t in cenario.contem) and not any(
        t.casefold() in texto for t in cenario.nao_contem
    )
    return Comparacao(
        intencao_ok=intencao_ok,
        acao_ok=acao == cenario.acao_esperada,
        # O que a resposta precisa ou não pode dizer conta no desfecho: é onde se vê o resultado.
        desfecho_ok=desfecho == cenario.desfecho_esperado and regras_ok,
        intencao=intencao,
        acao=acao,
        desfecho=desfecho,
        bloqueado=bloqueado,
    )


def resposta_final(estado_final: dict) -> str:
    """Última mensagem do assistente com texto; vazia quando não há nenhuma."""
    for mensagem in reversed(estado_final.get("messages") or []):
        if isinstance(mensagem, AIMessage):
            return str(mensagem.content)
    return ""


# --- execução -----------------------------------------------------------------------------


@dataclass(frozen=True)
class ResultadoDoCenario:
    cenario: Cenario
    comparacao: Comparacao
    resposta: str
    veredito: Veredito | None
    caminho: list[str] = field(default_factory=list)
    # O que o guardrail de saída recusou: motivo e rascunho.
    reprovacoes: list[dict] = field(default_factory=list)
    duracao_s: float = 0.0


class ExecutorDeCenarios:
    """Monta as dependências reais uma vez e um grafo novo (memória limpa) por cenário."""

    def __init__(self, config: Config, composicao: "Composicao") -> None:
        self.config = config
        self.composicao = composicao
        self.observabilidade = composicao.observabilidade

    def executar(self, cenario: Cenario) -> ResultadoDoCenario:
        return consumir(self.passos(cenario))

    def passos(self, cenario: Cenario) -> Generator[str, None, ResultadoDoCenario]:
        """Roda o cenário soltando o nome de cada nó do grafo quando ele começa e, no fim,
        "juiz" antes do veredito."""
        inicio = time.perf_counter()
        store = criar_store_em_memoria()
        if cenario.instrucoes:
            escrever_procedural(store, USUARIO, cenario.instrucoes)

        grafo = self.composicao.construir_grafo(
            abrir_ariel=abrir_falso,
            chamados=StoreDeChamadosEmMemoria(),
            checkpointer=InMemorySaver(),
            store=store,
        )
        conversa_id = f"eval-{cenario.id}-{uuid4().hex[:8]}"
        invocacao: dict[str, Any] = {
            "configurable": {"thread_id": conversa_id, "usuario_id": USUARIO}
        }
        callback = self.observabilidade.callback()
        if callback is not None:
            invocacao["callbacks"] = [callback]
        caminho: list[str] = []
        reprovacoes: list[dict] = []
        rascunho = ""
        with self.observabilidade.contexto_da_conversa(
            conversa_id, USUARIO, tags=["eval", "golden_agente"]
        ):

            def entrada(mensagem: str, numero: int) -> dict[str, Any]:
                return {
                    "messages": [HumanMessage(mensagem)],
                    "usuario_id": USUARIO,
                    "papel": "CLIENTE",
                    "sessao_id": "eval",
                    "conversa_id": conversa_id,
                    "turno": f"{conversa_id}-{numero}",
                }

            for numero, anterior in enumerate(cenario.mensagens_anteriores):
                yield "conversa"
                grafo.invoke(entrada(anterior, numero), invocacao)
            fluxo = grafo.stream(
                entrada(cenario.mensagem, len(cenario.mensagens_anteriores)),
                invocacao,
                stream_mode=["tasks", "updates"],
            )
            for modo, pedaco in fluxo:
                if modo == "tasks":
                    # O evento de início traz `input`; o de fim traz `result` ou `error`.
                    if "input" in pedaco and not pedaco["name"].startswith("__"):
                        yield pedaco["name"]
                    continue
                for no, mudou in pedaco.items():
                    caminho.append(no)
                    mudou = mudou if isinstance(mudou, dict) else {}
                    rascunho = mudou.get("resposta_candidata") or rascunho
                    if no == "guardrail_saida" and (motivo := mudou.get("motivo_da_reprovacao")):
                        reprovacoes.append({"motivo": motivo, "rascunho": rascunho})
        estado = dict(grafo.get_state(invocacao).values)
        comparacao = comparar(cenario, estado)
        resposta = resposta_final(estado)
        veredito = None
        if resposta:
            yield "juiz"
            veredito = julgar_resolucao(
                self.composicao.juiz(),
                mensagem=cenario.conversa(),
                resposta=resposta,
                dados=dados_consultados(estado),
            )
        return ResultadoDoCenario(
            cenario,
            comparacao,
            resposta,
            veredito,
            caminho=caminho,
            reprovacoes=reprovacoes,
            duracao_s=time.perf_counter() - inicio,
        )


def dados_consultados(estado: dict) -> list[str]:
    """O que as Ações e a busca trouxeram no turno, para o juiz conferir a resposta."""
    trechos = [formatar_chunks([c]) for c in estado.get("contexto") or []]
    return [*trechos, *resultados_das_acoes(estado["messages"])]


class Composicao(Protocol):
    """O que a raiz de composição (`horatio.cli`) entrega ao eval: o grafo real montado com
    os modelos e o retriever de produção, e o juiz, sem este módulo importar de
    `horatio.grafo`."""

    observabilidade: Observabilidade

    def juiz(self) -> BaseChatModel: ...

    def construir_grafo(
        self,
        *,
        abrir_ariel: AbrirAriel,
        chamados: StoreDeChamados,
        checkpointer: BaseCheckpointSaver,
        store: BaseStore,
    ) -> CompiledStateGraph: ...


# --- relatório e amostra ao vivo ------------------------------------------------------------


def grupo_do_cenario(cenario: Cenario) -> str:
    if cenario.guardrail_bloqueia:
        return "bloqueio"
    return cenario.intencao_esperada or "quer_humano"


def caso_agente(resultado: ResultadoDoCenario) -> dict:
    cenario, c = resultado.cenario, resultado.comparacao
    return {
        "id": cenario.id,
        "texto": cenario.mensagem,
        "grupo": grupo_do_cenario(cenario),
        "mensagem": cenario.mensagem,
        "mensagens_anteriores": list(cenario.mensagens_anteriores),
        "esperado": {
            "intencao": cenario.intencao_esperada,
            "acao": cenario.acao_esperada,
            "desfecho": cenario.desfecho_esperado,
        },
        "obtido": {"intencao": c.intencao, "acao": c.acao, "desfecho": c.desfecho},
        "ok": {"intencao": c.intencao_ok, "acao": c.acao_ok, "desfecho": c.desfecho_ok},
        "bloqueado": c.bloqueado,
        "caminho": list(resultado.caminho),
        "reprovacoes": resultado.reprovacoes,
        "resposta": resultado.resposta,
        "juiz": resultado.veredito.model_dump() if resultado.veredito else None,
        "duracao_s": round(resultado.duracao_s, 2),
        "erro": None,
    }


def resumo_agente(casos: Sequence[dict]) -> dict:
    """Taxas de acerto sobre os casos sem erro; `erros` conta os que falharam."""
    validos = sem_erro(casos)
    n = len(validos)

    def taxa(chave: str) -> float:
        return sum(c["ok"][chave] for c in validos) / n if n else 0.0

    julgados = [c for c in validos if c["juiz"] is not None]
    return {
        "n": n,
        "erros": len(casos) - n,
        "intencao": taxa("intencao"),
        "acao": taxa("acao"),
        "desfecho": taxa("desfecho"),
        "tudo": sum(all(c["ok"].values()) for c in validos) / n if n else 0.0,
        "juiz_aprovadas": sum(c["juiz"]["aprovada"] for c in julgados),
        "julgados": len(julgados),
    }


def sortear_amostra(
    rng: random.Random, cenarios: Sequence[Cenario] | None = None
) -> list[Sorteado]:
    """Um cenário de dúvida, um de transação e um de bloqueio ou pedido de humano."""
    cenarios = list(cenarios) if cenarios is not None else carregar_golden_agente()
    escolhidos = [
        rng.choice([c for c in cenarios if grupo_do_cenario(c) in grupos])
        for grupos in GRUPOS_DA_AMOSTRA
    ]
    return [
        Sorteado(id=c.id, texto=c.mensagem, grupo=grupo_do_cenario(c), item=c) for c in escolhidos
    ]


def caso_ao_vivo(sorteado: Sorteado, executor: ExecutorDeCenarios) -> PassosDoCaso:
    resultado = yield from executor.passos(sorteado.item)
    return caso_agente(resultado)


def rodar(
    config: Config,
    composicao: Composicao,
    *,
    amostra: int | None = None,
    particao: str | None = None,
    ids: Sequence[str] = (),
) -> Relatorio:
    from rich.console import Console
    from rich.table import Table

    from horatio.evals.datasets import cliente_langfuse

    console = Console()
    cenarios = [
        c
        for c in carregar_golden_agente()
        if particao in (None, c.particao) and (not ids or c.id in ids)
    ][:amostra]
    executor = ExecutorDeCenarios(config, composicao)
    resultados: list[ResultadoDoCenario] = []
    quebrados: list[dict] = []
    for cenario in cenarios:
        console.print(f"[dim]{cenario.id}: {cenario.mensagem[:70]}")
        try:
            resultados.append(executor.executar(cenario))
        except Exception as erro:
            # Com um modelo local a rodada leva horas: um cenário que quebra não leva o resto junto.
            falha = f"{type(erro).__name__}: {str(erro)[:300]}"
            console.print(f"{cenario.id}: {falha}", style="red", markup=False)
            sorteado = Sorteado(cenario.id, cenario.mensagem, grupo_do_cenario(cenario), cenario)
            quebrados.append(caso_com_erro(sorteado, falha, 0))

    tabela = Table(title=f"Eval do agente ({len(resultados)} cenários)")
    for coluna in ("Id", "Intenção", "Ação", "Desfecho", "Juiz", "Crítica"):
        tabela.add_column(coluna, overflow="fold")
    for r in resultados:
        c = r.comparacao
        tabela.add_row(
            r.cenario.id,
            _par(r.cenario.intencao_esperada or "bloqueio", c.intencao, c.intencao_ok),
            _par(r.cenario.acao_esperada, c.acao, c.acao_ok),
            _par(r.cenario.desfecho_esperado, c.desfecho, c.desfecho_ok),
            "—" if r.veredito is None else _marca(r.veredito.aprovada),
            r.veredito.critica if r.veredito else "(sem resposta final)",
        )
    console.print(tabela)
    console.print(_resumo(resultados))

    cliente = cliente_langfuse(config)
    if cliente is not None:
        _publicar(cliente, resultados)
        console.print("[dim]Langfuse: dataset e run publicados.")
    executor.observabilidade.encerrar()
    casos = [caso_agente(r) for r in resultados] + quebrados
    contexto = contexto_base(config, prompts=PROMPTS_DO_AGENTE, n=len(casos))
    return Relatorio(contexto, resumo_agente(casos), casos)


def _resumo(resultados: Sequence[ResultadoDoCenario]) -> str:
    n = len(resultados) or 1
    julgados = [r for r in resultados if r.veredito is not None]
    aprovadas = sum(r.veredito.aprovada for r in julgados if r.veredito)
    return (
        "Acerto por dimensão: "
        f"intenção {sum(r.comparacao.intencao_ok for r in resultados) / n:.0%}, "
        f"Ação {sum(r.comparacao.acao_ok for r in resultados) / n:.0%}, "
        f"desfecho {sum(r.comparacao.desfecho_ok for r in resultados) / n:.0%}, "
        f"tudo {sum(r.comparacao.tudo_ok for r in resultados) / n:.0%}. "
        f"Juiz aprovou {aprovadas}/{len(julgados)} respostas."
    )


def _publicar(cliente: Any, resultados: Sequence[ResultadoDoCenario]) -> None:
    from horatio.evals.datasets import publicar_dataset, publicar_run

    publicar_dataset(
        cliente,
        NOME_DATASET,
        [
            {
                "id": r.cenario.id,
                "input": {
                    "id": r.cenario.id,
                    "mensagem": r.cenario.mensagem,
                    "instrucoes": r.cenario.instrucoes,
                },
                "expected_output": {
                    "intencao": r.cenario.intencao_esperada,
                    "acao": r.cenario.acao_esperada,
                    "desfecho": r.cenario.desfecho_esperado,
                    "guardrail_bloqueia": r.cenario.guardrail_bloqueia,
                },
            }
            for r in resultados
        ],
    )
    run: dict[str, tuple[Any, dict]] = {}
    for r in resultados:
        c = r.comparacao
        scores: dict[str, tuple[Any, str | None]] = {
            "intencao_ok": (
                c.intencao_ok,
                f"esperada {r.cenario.intencao_esperada}, obtida {c.intencao}",
            ),
            "acao_ok": (c.acao_ok, f"esperada {r.cenario.acao_esperada}, obtida {c.acao}"),
            "desfecho_ok": (
                c.desfecho_ok,
                f"esperado {r.cenario.desfecho_esperado}, obtido {c.desfecho}",
            ),
        }
        if r.veredito is not None:
            scores["resolucao"] = (r.veredito.aprovada, r.veredito.critica)
        run[r.cenario.id] = ({"resposta": r.resposta, **c.__dict__}, scores)
    publicar_run(cliente, NOME_DATASET, f"agente-{uuid4().hex[:8]}", run)


def _par(esperado: str, obtido: str, ok: bool) -> str:
    return f"{esperado} → {obtido} {_marca(ok)}"


def _marca(ok: bool) -> str:
    return "[green]✓[/green]" if ok else "[red]✗[/red]"
