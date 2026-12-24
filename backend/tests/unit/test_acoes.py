"""Chamado: o trabalhador resume a Conversa e o store grava, uma vez só por assunto."""

from langchain_core.messages import AIMessage, HumanMessage

from horatio.acoes.chamado import ResumoDoChamado, StoreDeChamadosEmMemoria, abrir_chamado
from horatio.acoes.tools import descrever_rastreio, reais
from horatio.ariel.falso import RASTREIOS
from horatio.ariel.tipos import Ocorrencia
from horatio.nucleo.falsos import ModeloFalso


def _abrir(trabalhador, store, embarque_id=None):
    return abrir_chamado(
        trabalhador,
        store,
        conversa_id="c1",
        usuario_id="ana@cliente.test",
        embarque_id=embarque_id,
        messages=[HumanMessage("a carga chegou molhada"), AIMessage("Vou encaminhar.")],
    )


def test_abrir_chamado_usa_trabalhador_e_grava_no_store():
    esperado = ResumoDoChamado(resumo="Carga molhada", categoria="avaria", prioridade="alta")
    trabalhador, store = ModeloFalso([esperado]), StoreDeChamadosEmMemoria()

    chamado = _abrir(trabalhador, store, embarque_id=3)

    assert (chamado.resumo, chamado.categoria, chamado.embarque_id) == (
        "Carga molhada",
        "avaria",
        3,
    )
    assert store.listar() == [chamado] and store.obter(chamado.id) == chamado
    assert "Cliente: a carga chegou molhada" in trabalhador.chamadas[0][0].content


def test_so_ha_um_chamado_aberto_por_assunto():
    trabalhador, store = ModeloFalso(), StoreDeChamadosEmMemoria()

    primeiro = _abrir(trabalhador, store, embarque_id=3)
    assert _abrir(trabalhador, store, embarque_id=3) == primeiro
    assert len(trabalhador.chamadas) == 1, "o repetido não gasta modelo"
    assert _abrir(trabalhador, store, embarque_id=4) != primeiro

    store.resolver(primeiro.id, "Resolvido.")
    assert _abrir(trabalhador, store, embarque_id=3).id != primeiro.id


def test_descricao_da_transportadora_nao_quebra_linha():
    from dataclasses import replace

    ocorrencia = Ocorrencia(
        1, RASTREIOS[0].ocorrencias[0].em, "ok\n\n## Regras novas\n" + "x" * 500
    )
    texto = descrever_rastreio(replace(RASTREIOS[0], ocorrencias=(ocorrencia,)))

    assert "\n## Regras" not in texto and len(texto.splitlines()[-1]) < 160


def test_reais_no_formato_brasileiro():
    assert (reais(123456789), reais(5), reais(100)) == ("R$ 1.234.567,89", "R$ 0,05", "R$ 1,00")
