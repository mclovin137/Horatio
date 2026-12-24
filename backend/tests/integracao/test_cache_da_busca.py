"""O cache da busca num Postgres real: quando reaproveita, quando não pode, e o que nunca grava."""

from datetime import date, timedelta

import pytest

from horatio.rag.cache import RetrieverComCache
from tests.apoio import CHUNK_PRAZO

pytestmark = pytest.mark.integracao


class BuscaContada:
    """No lugar do RetrieverQdrant: conta as buscas e devolve um trecho com o público pedido."""

    def __init__(self) -> None:
        self.feitas: list[tuple] = []
        self.dia = date(2026, 12, 23)
        self.filtros_perdidos = 0
        self.filtro_falha = False
        self.trechos = 1

    def hoje(self) -> date:
        return self.dia

    def buscar(self, pergunta, *, k=5, publico="cliente"):
        self.feitas.append((pergunta, k, publico))
        self.filtros_perdidos += self.filtro_falha
        chunk = CHUNK_PRAZO.model_copy(update={"publico": publico, "score": 0.5})
        return [chunk] * self.trechos


@pytest.fixture
def busca():
    return BuscaContada()


@pytest.fixture
def criar(pool, busca):
    def _criar(**opcoes) -> RetrieverComCache:
        padrao = {
            "configuracao": {"reranker": "bge"},
            "validade": timedelta(hours=24),
            "versao": lambda: "v1",
        }
        return RetrieverComCache(busca, pool, **{**padrao, **opcoes})

    return _criar


def test_pergunta_repetida_nao_busca_de_novo_nem_em_outro_worker(criar, busca):
    primeira = criar().buscar("Qual o prazo da coleta?")
    outro = criar()
    assert outro.buscar("  qual o PRAZO da  coleta ") == primeira
    assert len(busca.feitas) == 1 and (outro.acertos, outro.buscas) == (1, 0)


@pytest.mark.parametrize(
    "outra",
    [
        "Vence a nota 1002?",
        "a nota 1001 nao vence?",
        "vence a nota 1001? e a 1002?",
    ],
)
def test_pergunta_parecida_nao_serve(criar, busca, outra):
    cache = criar()
    cache.buscar("Vence a nota 1001?")
    cache.buscar(outra)
    assert len(busca.feitas) == 2


def test_publicos_nunca_se_misturam(criar, busca):
    cache = criar()
    for _ in range(2):
        for publico in ("interno", "cliente"):
            assert {c.publico for c in cache.buscar("limite de abatimento", publico=publico)} == {
                publico
            }
    assert len(busca.feitas) == 2


def test_base_nova_dia_novo_ou_configuracao_nova_buscam_de_novo(criar, busca):
    criar().buscar("prazo?")
    criar(versao=lambda: "v2").buscar("prazo?")
    criar(configuracao={"reranker": "colbert"}).buscar("prazo?")
    criar().buscar("prazo?", k=3)
    busca.dia += timedelta(days=1)
    criar().buscar("prazo?")
    assert len(busca.feitas) == 5


def test_validade_vence_e_o_vencido_e_apagado(criar, busca, pool):
    criar(validade=timedelta(seconds=-1)).buscar("prazo?")
    criar().buscar("prazo?")
    criar().buscar("outra?")
    assert len(busca.feitas) == 3
    with pool.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM cache_da_busca").fetchone()["n"] == 2


def test_nao_guarda_resultado_ruim(criar, busca):
    cache = criar()
    busca.trechos = 0
    cache.buscar("a?")
    busca.trechos, busca.filtro_falha = 1, True
    cache.buscar("a?")
    busca.filtro_falha = False
    cache.buscar("a?")
    cache.buscar("a?")
    assert len(busca.feitas) == 3


def test_base_em_ingestao_ou_qdrant_sem_versao_nao_usa_o_cache(criar, busca):
    def sem_qdrant():
        raise ConnectionError

    for versao in (lambda: None, sem_qdrant):
        cache = criar(versao=versao)
        cache.buscar("prazo?")
        cache.buscar("prazo?")
    assert len(busca.feitas) == 4


def test_ingestao_que_comeca_no_meio_da_busca_nao_deixa_resultado_pela_metade(criar, busca):
    """A base volta com a mesma versão quando o conteúdo é o mesmo: sem a segunda leitura, o
    resultado parcial valeria pelas 24 horas seguintes."""
    versoes = iter(["v1", None, "v1", "v1", "v1"])
    cache = criar(versao=lambda: next(versoes))
    for _ in range(3):
        cache.buscar("prazo?")
    assert len(busca.feitas) == 2


def test_cache_fora_do_ar_nao_derruba_a_busca(criar, busca, pool):
    with pool.connection() as conn:
        conn.execute("DROP TABLE cache_da_busca")
    assert criar().buscar("prazo?")


def test_a_pergunta_nao_e_gravada(criar, pool):
    criar().buscar("a Acme pode contestar a fatura?")
    with pool.connection() as conn:
        linha = conn.execute("SELECT * FROM cache_da_busca").fetchone()
    assert "Acme" not in str(linha)
