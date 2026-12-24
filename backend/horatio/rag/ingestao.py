"""Ingestão: lê a Base de Conhecimento, divide e indexa na coleção da variante, só o que mudou.

Cada ponto leva a marca do documento de onde veio (`versao_do_documento`). Na ingestão seguinte,
o documento com a mesma marca é pulado, o que mudou é trocado inteiro, e o que saiu da pasta sai do
índice. Calcular embeddings é a parte cara, e uma política muda por vez.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from qdrant_client import QdrantClient

from horatio.rag.chunkers import Chunk, Chunker
from horatio.rag.colecao import nome_da_colecao
from horatio.rag.documentos import carregar_documentos
from horatio.rag.embedders import Embedder
from horatio.rag.indice import (
    apagar_documentos,
    criar_colecao,
    gravar_versao,
    indexar_chunks,
    limpar_versao,
    versoes_dos_documentos,
)

PASTA_PADRAO = Path(__file__).parent / "base_de_conhecimento"


@dataclass(frozen=True)
class Resultado:
    chunks: int
    """Trechos na base inteira, depois da ingestão."""
    indexados: int
    """Documentos novos ou mudados."""
    iguais: int
    removidos: int


def ingerir(
    pasta: Path,
    client: QdrantClient,
    embedder: Embedder,
    chunker: Chunker,
    *,
    com_colbert: bool = True,
    recriar: bool = False,
) -> Resultado:
    """Com `recriar`, apaga a coleção e indexa tudo de novo: é o caminho para um esquema novo."""
    por_documento = {d.nome: chunker.dividir(d) for d in carregar_documentos(pasta)}
    marcas = {nome: marca(chunks, com_colbert) for nome, chunks in por_documento.items()}
    colecao = nome_da_colecao(embedder.nome, chunker.nome)
    criar_colecao(client, colecao, embedder.dims, recriar=recriar)
    antes = versoes_dos_documentos(client, colecao)
    mudados = [nome for nome in por_documento if antes.get(nome) != marcas[nome]]
    removidos = [nome for nome in antes if nome not in por_documento]
    if mudados or removidos:
        limpar_versao(client, colecao)  # base pela metade: o cache da busca não pode guardar
        # O documento mudado sai antes de entrar: a versão nova pode ter menos trechos.
        apagar_documentos(client, colecao, [*removidos, *(n for n in mudados if n in antes)])
        for nome in mudados:
            indexar_chunks(
                client,
                colecao,
                por_documento[nome],
                embedder,
                com_colbert=com_colbert,
                versao=marcas[nome],
            )
    todos = [chunk for chunks in por_documento.values() for chunk in chunks]
    gravar_versao(client, colecao, todos)
    return Resultado(len(todos), len(mudados), len(por_documento) - len(mudados), len(removidos))


def marca(chunks: list[Chunk], com_colbert: bool) -> str:
    """Muda com o texto, com os metadados e com a forma de dividir."""
    conteudo = "\n".join(c.model_dump_json(exclude={"score"}) for c in chunks)
    return hashlib.sha256(f"{com_colbert}\n{conteudo}".encode()).hexdigest()[:16]
