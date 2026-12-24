"""Rerankers que leem a pergunta e o trecho juntos (cross-encoders), na CPU, via fastembed.

O Qdrant devolve os candidatos já fundidos e o modelo dá uma nota a cada um. Só entram modelos
multilíngues com licença que permite uso comercial.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from horatio.rag.falsos import RerankerFalso


@dataclass(frozen=True)
class ModeloDeRerank:
    repositorio: str
    arquivo: str


MODELOS = {
    # 571 MB, Apache 2.0. O mMiniLM do MS MARCO multilíngue é menor, mas não melhorou a busca
    # (docs/avaliacoes/fase-8c-reranker.md).
    "bge": ModeloDeRerank("onnx-community/bge-reranker-v2-m3-ONNX", "onnx/model_quantized.onnx"),
}


@lru_cache
def modelo_de_rerank(nome: str, falso: bool = False) -> Any:
    if falso:
        return RerankerFalso()
    from fastembed.common.model_description import ModelSource
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    modelo = MODELOS[nome]
    # O `lru_cache` garante um registro só: repetir o nome é erro no fastembed.
    TextCrossEncoder.add_custom_model(
        modelo.repositorio,
        sources=ModelSource(hf=modelo.repositorio),
        model_file=modelo.arquivo,
    )
    return TextCrossEncoder(modelo.repositorio)


def notas(nome: str, pergunta: str, textos: Sequence[str], *, falso: bool = False) -> list[float]:
    if not textos:
        return []
    return [float(n) for n in modelo_de_rerank(nome, falso).rerank(pergunta, list(textos))]
