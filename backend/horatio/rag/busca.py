"""Retriever: busca híbrida numa única chamada da Query API do Qdrant.

Dois prefetches (denso e BM25, com o mesmo filtro de payload) são fundidos por RRF.
Com reranker ColBERT, a fusão vira um prefetch intermediário e o query principal é o
multivetor ColBERT da pergunta (MaxSim). Os outros rerankers rodam aqui, depois da fusão, sobre
`candidatos_por_prefetch` trechos. Se o filtro sugerido devolver menos que
`minimo_candidatos`, ele perde um campo por vez. O filtro obrigatório (público e vigência)
está em todas as tentativas, inclusive na última, sem filtro sugerido nenhum.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal, Protocol

from qdrant_client import QdrantClient, models

from horatio.rag.chunkers import Chunk
from horatio.rag.embedders import Embedder
from horatio.rag.filtro import FiltroDeBusca, Publico, montar_filtro
from horatio.rag.indice import (
    NOME_VETOR_COLBERT,
    NOME_VETOR_DENSO,
    NOME_VETOR_ESPARSO,
    modelo_bm25,
    modelo_colbert,
    vetor_esparso,
)
from horatio.rag.rerankers import MODELOS, notas
from horatio.rag.self_querying import SelfQuerying

Reranker = Literal["colbert", "bge", "nenhum"]


def formatar_chunks(chunks: Sequence[Chunk | dict]) -> str:
    """Trechos como `[documento] texto`, para prompts e para o Guardrail de saída."""
    linhas = []
    for chunk in chunks:
        dados = chunk if isinstance(chunk, dict) else chunk.model_dump()
        texto = Chunk.model_validate(dados).com_titulo()
        linhas.append(f"[{dados.get('documento', '')}] {texto}")
    return "\n\n".join(linhas) or "(nenhum trecho encontrado)"


class Retriever(Protocol):
    """`publico` tem como padrão o mais restrito: quem esquecer de informar mostra menos."""

    def buscar(self, pergunta: str, *, k: int = 5, publico: Publico = "cliente") -> list[Chunk]: ...


class RetrieverFalso:
    """Devolve sempre a mesma lista e guarda as perguntas recebidas."""

    def __init__(self, chunks: list[Chunk]) -> None:
        self.chunks = list(chunks)
        self.perguntas: list[str] = []

    def buscar(self, pergunta: str, *, k: int = 5, publico: Publico = "cliente") -> list[Chunk]:
        self.perguntas.append(pergunta)
        return self.chunks[:k]


@dataclass(frozen=True)
class VetoresDaPergunta:
    denso: list[float]
    esparso: models.SparseVector
    colbert: list[list[float]] | None


class RetrieverQdrant:
    def __init__(
        self,
        client: QdrantClient,
        colecao: str,
        embedder: Embedder,
        *,
        reranker: Reranker = "colbert",
        self_querying: SelfQuerying | None = None,
        minimo_candidatos: int = 3,
        candidatos_por_prefetch: int = 20,
        hoje: Callable[[], date] = date.today,
    ) -> None:
        self.client = client
        self.colecao = colecao
        self.embedder = embedder
        self.reranker = reranker
        self.self_querying = self_querying
        self.minimo_candidatos = minimo_candidatos
        self.candidatos_por_prefetch = candidatos_por_prefetch
        self.hoje = hoje
        self.filtros_perdidos = 0
        self.ultimo_filtro: FiltroDeBusca | None = None

    def buscar(
        self,
        pergunta: str,
        *,
        k: int = 5,
        publico: Publico = "cliente",
        filtro: FiltroDeBusca | None = None,
    ) -> list[Chunk]:
        """`filtro` explícito tem precedência; sem ele, o self-querying gera um (se houver)."""
        if filtro is None and self.self_querying is not None:
            filtro = self.self_querying.gerar_filtro(pergunta)
            if filtro is None:
                self.filtros_perdidos += 1
        vetores = self._vetores(pergunta)
        hoje = self.hoje()
        reordenar = self.reranker in MODELOS
        limite = max(k, self.candidatos_por_prefetch) if reordenar else k
        resultados: list[Chunk] = []
        for tentativa in (filtro or FiltroDeBusca()).relaxamentos():
            self.ultimo_filtro = None if tentativa.vazio() else tentativa
            condicao = montar_filtro(tentativa, publico=publico, hoje=hoje)
            resultados = self._consultar(vetores, limite, condicao)
            if len(resultados) >= self.minimo_candidatos:
                break
        return self._reordenar(pergunta, resultados)[:k] if reordenar else resultados

    def _reordenar(self, pergunta: str, chunks: list[Chunk]) -> list[Chunk]:
        textos = [c.com_titulo() for c in chunks]
        valores = notas(self.reranker, pergunta, textos, falso=self.embedder.falso)
        com_nota = [c.model_copy(update={"score": n}) for c, n in zip(chunks, valores, strict=True)]
        return sorted(com_nota, key=lambda c: c.score or 0.0, reverse=True)

    def aquecer(self) -> None:
        """Carrega os modelos antes da primeira pergunta, que senão esperaria por eles."""
        self._vetores("aquecimento")
        if self.reranker in MODELOS:
            notas(self.reranker, "aquecimento", ["aquecimento"], falso=self.embedder.falso)

    def _vetores(self, pergunta: str) -> "VetoresDaPergunta":
        """Calculados uma vez só: afrouxar o filtro repete a consulta, não os modelos."""
        falso = self.embedder.falso
        return VetoresDaPergunta(
            denso=self.embedder.embed([pergunta])[0],
            esparso=vetor_esparso(next(iter(modelo_bm25(falso).query_embed(pergunta)))),
            colbert=(
                next(iter(modelo_colbert(falso).query_embed(pergunta))).tolist()
                if self.reranker == "colbert"
                else None
            ),
        )

    def _consultar(
        self, vetores: "VetoresDaPergunta", k: int, filtro: models.Filter
    ) -> list[Chunk]:
        candidatos = [
            models.Prefetch(
                query=query, using=using, filter=filtro, limit=self.candidatos_por_prefetch
            )
            for query, using in (
                (vetores.denso, NOME_VETOR_DENSO),
                (vetores.esparso, NOME_VETOR_ESPARSO),
            )
        ]
        fusao = models.FusionQuery(fusion=models.Fusion.RRF)
        parametros: dict[str, Any]
        if vetores.colbert is not None:
            parametros = {
                "prefetch": models.Prefetch(
                    prefetch=candidatos, query=fusao, limit=self.candidatos_por_prefetch
                ),
                "query": vetores.colbert,
                "using": NOME_VETOR_COLBERT,
            }
        else:
            parametros = {"prefetch": candidatos, "query": fusao}
        resposta = self.client.query_points(
            collection_name=self.colecao,
            limit=k,
            with_payload=True,
            query_filter=filtro,
            **parametros,
        )
        return [self._chunk(ponto) for ponto in resposta.points]

    @staticmethod
    def _chunk(ponto: models.ScoredPoint) -> Chunk:
        payload = dict(ponto.payload or {})
        payload["score"] = float(ponto.score)
        return Chunk.model_validate(payload)
