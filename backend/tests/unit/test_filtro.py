"""O filtro obrigatório (público e vigência) e o sugerido pelo modelo, traduzidos para o Qdrant."""

from datetime import date
from typing import get_args

import pytest
from langchain_core.messages import HumanMessage, SystemMessage
from qdrant_client import models

from horatio.nucleo.falsos import ModeloFalso
from horatio.rag.documentos import carregar_documentos
from horatio.rag.filtro import OPCOES, FiltroDeBusca, Publico, montar_filtro
from horatio.rag.ingestao import PASTA_PADRAO
from horatio.rag.self_querying import SelfQuerying

HOJE = date(2026, 12, 22)


def por_campo(filtro: models.Filter) -> dict[str, models.FieldCondition]:
    return {c.key: c for c in filtro.must if isinstance(c, models.FieldCondition)}


@pytest.mark.parametrize("sugerido", [None, FiltroDeBusca(), FiltroDeBusca(categoria="avaria")])
def test_publico_e_vigencia_estao_em_todo_filtro(sugerido):
    campos = por_campo(montar_filtro(sugerido, publico="cliente", hoje=HOJE))

    assert campos["publico"].match == models.MatchAny(any=["cliente"])
    assert str(campos["vigencia"].range.lte).startswith("2026-12-22")


@pytest.mark.parametrize(
    ("publico", "visiveis"),
    [
        ("cliente", {"cliente"}),
        ("interno", {"cliente", "interno"}),
    ],
)
def test_cada_publico_so_enxerga_o_que_e_dele(publico, visiveis):
    campos = por_campo(montar_filtro(None, publico=publico, hoje=HOJE))
    assert set(campos["publico"].match.any) == visiveis


def test_publico_desconhecido_e_erro_e_nao_busca_aberta():
    with pytest.raises(KeyError):
        montar_filtro(None, publico="visitante", hoje=HOJE)  # type: ignore[arg-type]


def test_o_modelo_nao_tem_como_pedir_publico():
    assert "publico" not in FiltroDeBusca.model_fields
    assert not FiltroDeBusca.model_validate({"publico": "interno"}).model_dump(exclude_none=True)
    assert set(get_args(Publico)) == {"cliente", "interno"}


def test_valor_que_nao_existe_vira_campo_vazio():
    filtro = FiltroDeBusca(categoria="frete", tipo="politica")
    assert filtro == FiltroDeBusca(tipo="politica")


def test_relaxa_um_campo_por_vez_e_deixa_a_categoria_por_ultimo():
    filtro = FiltroDeBusca(categoria="avaria", tipo="politica")
    assert list(filtro.relaxamentos()) == [
        filtro,
        FiltroDeBusca(categoria="avaria"),
        FiltroDeBusca(),
    ]
    assert list(FiltroDeBusca().relaxamentos()) == [FiltroDeBusca()]


def test_toda_categoria_tem_documento_e_todo_documento_tem_categoria_conhecida():
    documentos = carregar_documentos(PASTA_PADRAO)
    assert {d.categoria for d in documentos} == set(OPCOES["categoria"])
    assert {d.tipo for d in documentos} == set(OPCOES["tipo"])


def test_self_querying_usa_o_trabalhador_com_saida_estruturada():
    esperado = FiltroDeBusca(categoria="avaria")
    trabalhador = ModeloFalso([esperado])

    filtro = SelfQuerying(trabalhador).gerar_filtro("chegou quebrado, e agora?")

    assert filtro == esperado
    sistema, pergunta = trabalhador.chamadas[-1]
    assert isinstance(sistema, SystemMessage) and isinstance(pergunta, HumanMessage)
    assert pergunta.content == "chegou quebrado, e agora?"
    # O prompt ensina todos os valores que o filtro aceita.
    for valores in OPCOES.values():
        assert all(valor in sistema.content for valor in valores)


def test_self_querying_que_falha_nao_sugere_filtro():
    """O modelo às vezes recusa e não chama a ferramenta (a Groq responde 400). O turno segue
    só com o filtro obrigatório."""

    class TrabalhadorQueRecusa:
        def with_structured_output(self, _schema):
            return self

        def invoke(self, *_args, **_kwargs):
            raise RuntimeError("Tool choice is required, but model did not call a tool")

    assert SelfQuerying(TrabalhadorQueRecusa()).gerar_filtro("oi") is None
