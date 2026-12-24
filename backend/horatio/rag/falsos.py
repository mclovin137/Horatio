"""Dublês do BM25 e do ColBERT: com o embedder falso, a ingestão e a busca rodam inteiras sem
baixar modelo nenhum. Seguem a parte da interface do fastembed que `indice` e `busca` usam."""

import hashlib
import re
from collections import Counter
from collections.abc import Iterable, Iterator

import numpy as np

from horatio.nucleo.textos import sem_acento

# Sem isto, "até quando posso" pesa tanto quanto "cancelar", e o modo demonstração se perde numa
# base grande. O BM25 de verdade tem a própria lista.
_COMUNS = frozenset(
    "a ao aos as ate com como consigo da das de do dos e ela ele em essa esse esta este eu fazer "
    "foi ha isso ja la mais mas me meu meus minha minhas na nao nas no nos o os ou para pela pelo "
    "pode posso por preciso qual quais quando quanto que quero se sem ser seu sua tem tenho um uma "
    "voce voces".split()
)
_RADICAL = 6  # "cancelar" e "cancelamento" viram "cancel"


def _palavras(texto: str) -> list[str]:
    palavras = re.findall(r"\w+", sem_acento(texto))
    return [p[:_RADICAL] for p in palavras if p not in _COMUNS]


def _numero(palavra: str) -> int:
    return int(hashlib.md5(palavra.encode()).hexdigest()[:8], 16)


class VetorEsparsoFalso:
    def __init__(self, pesos: dict[int, float]) -> None:
        self._pesos = pesos

    def as_object(self) -> dict[str, list]:
        return {"indices": list(self._pesos), "values": list(self._pesos.values())}


class EsparsoFalso:
    """Contagem de palavras, com o hash da palavra como índice."""

    def embed(self, textos: Iterable[str]) -> Iterator[VetorEsparsoFalso]:
        for texto in textos:
            contagem = Counter(_numero(p) for p in _palavras(texto))
            yield VetorEsparsoFalso({i: float(n) for i, n in contagem.items()})

    def query_embed(self, texto: str) -> Iterator[VetorEsparsoFalso]:
        yield from self.embed([texto])


class ColbertFalso:
    """Um vetor por palavra, sorteado a partir do hash dela: palavras iguais batem entre si."""

    def __init__(self, dims: int) -> None:
        self._dims = dims

    def _vetor(self, palavra: str) -> np.ndarray:
        vetor = np.random.default_rng(_numero(palavra)).normal(size=self._dims)
        return vetor / np.linalg.norm(vetor)

    def embed(self, textos: Iterable[str]) -> Iterator[np.ndarray]:
        for texto in textos:
            yield np.stack([self._vetor(p) for p in _palavras(texto) or ["vazio"]])

    def query_embed(self, texto: str) -> Iterator[np.ndarray]:
        yield from self.embed([texto])


class RerankerFalso:
    """A nota é a parte das palavras da pergunta que aparece no trecho."""

    def rerank(self, pergunta: str, textos: Iterable[str]) -> Iterator[float]:
        palavras = set(_palavras(pergunta))
        for texto in textos:
            yield len(palavras & set(_palavras(texto))) / (len(palavras) or 1)
