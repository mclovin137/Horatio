"""Raiz de composição: o único lugar que liga configuração, pool, modelos, retriever, stores,
grafo, executor, worker e API.

Fica fora das pastas de conceito de propósito: é aqui que o grafo é entregue à fila (como um
`Executor`) e aos evals (como uma `Composicao`), e que o tipo de job `eval` é ligado à
amostra ao vivo, sem que nenhuma dessas pastas importe da outra (ver docs/adr/0005 e 0009).
"""

import logging
from collections.abc import Callable
from datetime import timedelta

import psycopg
from fastapi import FastAPI
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.store.base import BaseStore
from psycopg_pool import ConnectionPool
from qdrant_client import QdrantClient

from horatio.acesso.cofre import Cofre
from horatio.acesso.sessoes import ArielDaSessao
from horatio.acoes.chamado import StoreDeChamados, StoreDeChamadosPostgres
from horatio.api.app import criar_app
from horatio.ariel.falso import abrir_falso
from horatio.ariel.tipos import AbrirAriel
from horatio.conversas import historico, revisao
from horatio.conversas.historico import Prazos
from horatio.evals.ao_vivo import ExecutorDeAvaliacao
from horatio.evals.execucoes import RegistroPostgres
from horatio.fila.executor import ExecutorPorTipo
from horatio.fila.worker import Manutencao
from horatio.grafo.construtor import Dependencias, construir_grafo
from horatio.grafo.executor import ExecutorDoGrafo
from horatio.grafo.resposta_do_chamado import ExecutorDaResposta
from horatio.guardrails.entrada import REGRAS as REGRAS_DE_ENTRADA
from horatio.guardrails.saida import REGRAS as REGRAS_DE_SAIDA
from horatio.memoria.procedural import MemoriaProcedural
from horatio.memoria.store import criar_store_postgres
from horatio.nucleo.banco import criar_pool
from horatio.nucleo.config import Config
from horatio.nucleo.modelos import FabricaDeModelos
from horatio.observabilidade.langfuse import Observabilidade
from horatio.prompts import carregar_prompt
from horatio.rag.busca import RetrieverQdrant
from horatio.rag.cache import RetrieverComCache
from horatio.rag.colecao import nome_da_colecao
from horatio.rag.embedders import criar_embedder
from horatio.rag.indice import ler_versao
from horatio.rag.self_querying import SelfQuerying
from horatio.roteador.roteador import REGRAS as REGRAS_DO_ROTEADOR

log = logging.getLogger(__name__)


def montar_retriever(cfg: Config, fabrica: FabricaDeModelos) -> RetrieverQdrant:
    embedder = criar_embedder(cfg.embedder, cfg)
    return RetrieverQdrant(
        QdrantClient(url=cfg.qdrant_url),
        nome_da_colecao(embedder.nome, cfg.chunker),
        embedder,
        reranker=cfg.reranker,
        self_querying=SelfQuerying(fabrica.trabalhador()) if cfg.self_querying else None,
        minimo_candidatos=cfg.minimo_candidatos_filtrados,
        candidatos_por_prefetch=cfg.candidatos_da_busca,
    )


def com_cache(
    cfg: Config, retriever: RetrieverQdrant, pool: ConnectionPool
) -> RetrieverQdrant | RetrieverComCache:
    if not cfg.cache_da_busca_horas:
        return retriever
    return RetrieverComCache(
        retriever,
        pool,
        validade=timedelta(hours=cfg.cache_da_busca_horas),
        versao=lambda: ler_versao(retriever.client, retriever.colecao),
        configuracao={
            "colecao": retriever.colecao,
            "falso": retriever.embedder.falso,
            "reranker": cfg.reranker,
            "candidatos": cfg.candidatos_da_busca,
            "minimo": cfg.minimo_candidatos_filtrados,
            "filtro": cfg.modelo_trabalhador if cfg.self_querying else None,
        },
    )


def _contagem_do_cache(
    retriever: RetrieverQdrant | RetrieverComCache,
) -> Callable[[], tuple[int, int]] | None:
    if isinstance(retriever, RetrieverComCache):
        return lambda: (retriever.acertos, retriever.buscas)
    return None


CHAVE_DA_DEMONSTRACAO = "chave-publica-so-para-o-modo-demonstracao"


def montar_cofre(cfg: Config) -> Cofre:
    """Sem `CHAVE_DAS_SESSOES`, o sistema não sobe. No modo demonstração não há sessão de verdade
    para proteger, e uma chave fixa basta."""
    chave = cfg.chave_das_sessoes
    return Cofre(CHAVE_DA_DEMONSTRACAO if cfg.modelos_falsos and not chave else chave)


def montar_ariel(cfg: Config, pool: ConnectionPool) -> AbrirAriel:
    if cfg.modelos_falsos:
        return abrir_falso
    return ArielDaSessao(pool, montar_cofre(cfg), cfg.ariel_url)


def versoes(cfg: Config, sistema: "Sistema") -> dict[str, str]:
    """Com o que as respostas deste processo são feitas, para explicar depois uma resposta ruim."""
    regras = (REGRAS_DE_ENTRADA, REGRAS_DE_SAIDA, REGRAS_DO_ROTEADOR)
    return {
        "gerador": "falso" if cfg.modelos_falsos else cfg.modelo_gerador,
        "trabalhador": "falso" if cfg.modelos_falsos else cfg.modelo_trabalhador,
        "decisor": cfg.decisor,
        "indice": sistema.retriever.colecao,
        **{nome: str(carregar_prompt(nome).versao) for nome in ("agente", "gerar_resposta")},
        **{r.nome: str(r.versao) for r in regras},
    }


class Sistema:
    """As peças que o grafo usa, montadas uma vez por processo."""

    def __init__(self, cfg: Config, pool: ConnectionPool) -> None:
        self.cfg = cfg
        self.pool = pool
        self.fabrica = FabricaDeModelos(cfg)
        self.observabilidade = Observabilidade(cfg)  # antes do retriever: liga os prompts
        self.retriever = com_cache(cfg, montar_retriever(cfg, self.fabrica), pool)

    def juiz(self) -> BaseChatModel:
        return self.fabrica.juiz()

    def gerador(self) -> BaseChatModel:
        return self.fabrica.gerador()

    def construir_grafo(
        self,
        *,
        abrir_ariel: AbrirAriel,
        chamados: StoreDeChamados,
        checkpointer: BaseCheckpointSaver,
        store: BaseStore,
    ) -> CompiledStateGraph:
        deps = Dependencias(
            config=self.cfg,
            fabrica=self.fabrica,
            retriever=self.retriever,
            abrir_ariel=abrir_ariel,
            chamados=chamados,
            observabilidade=self.observabilidade,
        )
        return construir_grafo(deps, checkpointer=checkpointer, store=store)


def montar_executor(cfg: Config) -> ExecutorPorTipo:
    """O executor do worker: o grafo de produção para os jobs do chat (stores, checkpointer
    e Store do LangGraph no mesmo pool) e a amostra ao vivo para os jobs de eval."""
    pool = criar_pool(cfg.database_url)
    sistema = Sistema(cfg, pool)
    sistema.retriever.aquecer()
    chamados = StoreDeChamadosPostgres(pool)
    grafo = sistema.construir_grafo(
        abrir_ariel=montar_ariel(cfg, pool),
        chamados=chamados,
        checkpointer=PostgresSaver(pool),
        store=criar_store_postgres(pool),
    )
    do_grafo = ExecutorDoGrafo(
        grafo,
        observabilidade=sistema.observabilidade,
        tokens_antes_do_guardrail=cfg.tokens_antes_do_guardrail,
        bastidores=cfg.bastidores,
        coletar_sinais=cfg.coleta_de_evals,
        contagem_do_cache=_contagem_do_cache(sistema.retriever),
        versoes=lambda: versoes(cfg, sistema),
    )
    avaliacao = ExecutorDeAvaliacao(cfg, sistema, RegistroPostgres(pool))
    resposta = ExecutorDaResposta(grafo, chamados)
    return ExecutorPorTipo(
        {"mensagem": do_grafo, "resposta_do_chamado": resposta, "eval": avaliacao}
    )


def prazos_do_historico(cfg: Config) -> Prazos:
    return Prazos(dias=cfg.historico_dias, com_chamado=cfg.historico_com_chamado_dias)


def montar_manutencao(cfg: Config) -> Manutencao:
    """A limpeza que o worker faz quando está à toa: o texto revisado e o histórico vencidos."""
    prazos = prazos_do_historico(cfg)

    def manter(conn: psycopg.Connection) -> bool:
        revisao.apagar_vencidas(conn)
        revisao.apagar_reprovadas(conn, cfg.revisao_dias)
        apagadas = historico.apagar_vencidas(conn, prazos)
        if apagadas:
            log.info("histórico: %s conversa(s) vencida(s) apagada(s)", apagadas)
        return apagadas == historico.LOTE

    return manter


def montar_api(cfg: Config) -> FastAPI:
    pool = criar_pool(cfg.database_url)
    memoria = MemoriaProcedural(criar_store_postgres(pool))
    return criar_app(
        cfg,
        pool=pool,
        cofre=montar_cofre(cfg),
        abrir_ariel=montar_ariel(cfg, pool),
        memoria_procedural=memoria,
    )
