"""Busca híbrida contra um Qdrant real, com a Base de Conhecimento de verdade.

Roda só com `QDRANT_URL` no ambiente. O embedder falso leva junto o BM25 e o ColBERT falsos,
então nada é baixado: aqui se testa filtro e isolamento, não qualidade de busca (essa é medida
por `horatio-evals rag`).
"""

import os
import shutil
import uuid
from datetime import date

import pytest
from qdrant_client import QdrantClient

from horatio.nucleo.falsos import ModeloFalso
from horatio.rag.busca import RetrieverQdrant
from horatio.rag.chunkers import ChunkerMarkdown
from horatio.rag.colecao import nome_da_colecao
from horatio.rag.documentos import carregar_documentos
from horatio.rag.embedders import EmbedderFalso
from horatio.rag.filtro import DOCUMENTOS_VISIVEIS, FiltroDeBusca
from horatio.rag.indice import (
    criar_colecao,
    gravar_versao,
    id_do_ponto,
    indexar_chunks,
    ler_versao,
)
from horatio.rag.ingestao import PASTA_PADRAO, ingerir
from horatio.rag.self_querying import SelfQuerying

pytestmark = pytest.mark.integracao
HOJE = date(2026, 12, 22)
TUDO = 5000  # mais que os trechos da base, para a busca devolver todos

FILTROS = [
    None,
    FiltroDeBusca(categoria="avaria", tipo="procedimento"),
    # Nenhum documento combina os dois: obriga a afrouxar.
    FiltroDeBusca(categoria="devolucao", tipo="procedimento"),
]


@pytest.fixture(scope="module")
def client() -> QdrantClient:
    url = os.environ.get("QDRANT_URL")
    if not url:
        pytest.skip("QDRANT_URL não definido")
    return QdrantClient(url=url)


@pytest.fixture(scope="module")
def colecao(client: QdrantClient, request) -> str:
    nome = f"politicas__teste__{uuid.uuid4().hex}"
    request.addfinalizer(lambda: client.delete_collection(nome))
    embedder = EmbedderFalso()
    criar_colecao(client, nome, embedder.dims, recriar=True)
    chunks = [c for d in carregar_documentos(PASTA_PADRAO) for c in ChunkerMarkdown().dividir(d)]
    # Um documento que só passa a valer no ano que vem.
    futuro = chunks[0].model_copy(update={"documento": "futuro.md", "vigencia": "2027-01-01"})
    assert len(chunks) < TUDO
    assert indexar_chunks(client, nome, [*chunks, futuro], embedder) == len(chunks) + 1
    return nome


@pytest.fixture
def buscador(client, colecao):
    def criar(**opcoes) -> RetrieverQdrant:
        opcoes = {"reranker": "nenhum", "hoje": lambda: HOJE, **opcoes}
        return RetrieverQdrant(client, colecao, EmbedderFalso(), **opcoes)

    return criar


@pytest.mark.parametrize("reranker", ["nenhum", "colbert", "bge"])
@pytest.mark.parametrize("filtro", FILTROS)
@pytest.mark.parametrize("publico", ["cliente", "interno"])
def test_nenhum_publico_alcanca_documento_de_outro(buscador, reranker, filtro, publico):
    """Pede a base inteira (k=TUDO), com e sem reranker, inclusive quando o filtro afrouxa."""
    chunks = buscador(
        reranker=reranker, minimo_candidatos=TUDO, candidatos_por_prefetch=TUDO
    ).buscar(
        "alçada de abatimento do atendente, como cobrar a transportadora",
        k=TUDO,
        publico=publico,
        filtro=filtro,
    )
    assert {c.publico for c in chunks} == set(DOCUMENTOS_VISIVEIS[publico])


def test_sem_informar_o_publico_vale_o_mais_restrito(buscador):
    chunks = buscador(candidatos_por_prefetch=TUDO).buscar("alçada interna de abatimento", k=TUDO)
    assert {c.publico for c in chunks} == {"cliente"}


def test_documento_que_ainda_nao_vale_nao_aparece(buscador):
    pergunta = "como registrar uma avaria"
    opcoes = {"candidatos_por_prefetch": TUDO}
    agora = buscador(**opcoes).buscar(pergunta, k=TUDO)
    depois = buscador(**opcoes, hoje=lambda: date(2027, 1, 1)).buscar(pergunta, k=TUDO)

    assert "futuro.md" not in {c.documento for c in agora}
    assert "futuro.md" in {c.documento for c in depois}


def test_filtro_sem_resultado_afrouxa_so_o_necessario(buscador):
    # Toda devolução é "politica": basta soltar o tipo.
    sugerido = FiltroDeBusca(categoria="devolucao", tipo="procedimento")
    trabalhador = ModeloFalso([sugerido])
    retriever = buscador(self_querying=SelfQuerying(trabalhador))

    chunks = retriever.buscar("como devolvo?")

    assert {c.documento for c in chunks} <= {"devolucao_de_carga.md", "cancelamento_de_embarque.md"}
    assert retriever.ultimo_filtro == FiltroDeBusca(categoria="devolucao")
    assert len(trabalhador.chamadas) == 1


def test_busca_com_colbert_devolve_ate_k_chunks_com_score(buscador):
    chunks = buscador(reranker="colbert").buscar("registrar carga avariada", k=3)

    assert 0 < len(chunks) <= 3
    assert all(isinstance(c.score, float) for c in chunks)
    assert "avaria_como_registrar.md" in {c.documento for c in chunks}


def test_bge_reordena_os_candidatos_da_fusao_e_devolve_so_k(buscador):
    retriever = buscador(reranker="bge")
    retriever.aquecer()
    chunks = retriever.buscar("registrar carga avariada", k=3)
    assert len(chunks) == 3
    assert chunks[0].documento == "avaria_como_registrar.md"
    assert [c.score for c in chunks] == sorted((c.score for c in chunks), reverse=True)


def test_versao_da_base_muda_com_o_conteudo_e_some_durante_a_ingestao(client):
    nome = f"politicas__teste__{uuid.uuid4().hex}"
    chunks = ChunkerMarkdown().dividir(carregar_documentos(PASTA_PADRAO)[0])
    try:
        criar_colecao(client, nome, EmbedderFalso().dims, recriar=True)
        assert ler_versao(client, nome) is None
        gravar_versao(client, nome, chunks)
        primeira = ler_versao(client, nome)
        gravar_versao(client, nome, list(reversed(chunks)))
        assert ler_versao(client, nome) == primeira
        mudado = chunks[0].model_copy(update={"texto": "Agora são 45 dias."})
        gravar_versao(client, nome, [mudado, *chunks[1:]])
        assert ler_versao(client, nome) not in (None, primeira)
        criar_colecao(client, nome, EmbedderFalso().dims, recriar=True)
        assert ler_versao(client, nome) is None
    finally:
        client.delete_collection(nome)


@pytest.fixture
def base(client, tmp_path):
    """Uma pasta com dois documentos, e a ingestão dela numa coleção só do teste."""
    for nome in ("coleta_nao_realizada.md", "extravio.md"):
        shutil.copy(PASTA_PADRAO / nome, tmp_path)
    embedder, chunker = EmbedderFalso(), ChunkerMarkdown()
    embedder.nome = f"teste_{uuid.uuid4().hex}"
    colecao = nome_da_colecao(embedder.nome, chunker.nome)
    yield tmp_path, lambda **o: ingerir(tmp_path, client, embedder, chunker, **o), colecao
    client.delete_collection(colecao)


def test_so_o_que_mudou_e_indexado_de_novo(client, base):
    pasta, rodar, colecao = base
    primeira = rodar()
    assert (primeira.indexados, primeira.iguais, primeira.removidos) == (2, 0, 0)
    versao = ler_versao(client, colecao)

    repetida = rodar()
    assert (repetida.indexados, repetida.iguais) == (0, 2)
    assert ler_versao(client, colecao) == versao

    extravio = pasta / "extravio.md"
    extravio.write_text(extravio.read_text("utf-8").split("## O que fazer")[0], encoding="utf-8")
    (pasta / "coleta_nao_realizada.md").unlink()
    mudada = rodar()
    assert (mudada.indexados, mudada.iguais, mudada.removidos) == (1, 0, 1)
    assert client.count(colecao).count == mudada.chunks < primeira.chunks
    assert ler_versao(client, colecao) not in (None, versao)

    assert rodar(recriar=True).indexados == 1


def test_documento_indexado_pela_metade_e_refeito(client, base):
    _, rodar, colecao = base
    total = rodar().chunks
    client.delete(colecao, [id_do_ponto("extravio.md", 1)], wait=True)

    assert rodar().indexados == 1
    assert client.count(colecao).count == total
