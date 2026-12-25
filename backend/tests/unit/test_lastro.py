"""A conferência da saída que não usa modelo: número sem origem e benefício prometido."""

import pytest

from horatio.guardrails.lastro import (
    COMPROMISSO,
    LINK,
    SEM_LASTRO,
    conferir,
    sem_links,
    sem_origem,
    tem_promessa,
)

RASTREIO = "- CT-e 1, previsão 22/12/2026: em trânsito.\n  - 15/12/2026 07:30: Em trânsito"


@pytest.mark.parametrize(
    "resposta",
    [
        "A previsão é 22/12/2026.",
        "A previsão é 22/12.",
        "Fica em R$ 1.250,5 ou R$ 1.250,50.",
        "A cotação vale 7 dias corridos, e a multa é de 2%.",
        "Está em trânsito.",
    ],
)
def test_numero_que_veio_das_fontes_passa(resposta):
    fontes = [RASTREIO, "R$ 1.250,50", "vale 7 dias corridos", "multa de 2%"]

    assert conferir(resposta, fontes) is None


@pytest.mark.parametrize(
    ("resposta", "solto"),
    [
        ("A previsão é 23/12/2026.", "23/12/2026"),
        ("A previsão é 22/12/2027.", "22/12/2027"),
        ("Custa R$ 1.250,00.", "R$ 1.250,00"),
        ("Chega em 3 dias.", "3 dias"),
        ("O desconto máximo é de 30%.", "30%"),
        ("O CT-e é " + "1" * 44, "1" * 44),
    ],
)
def test_numero_inventado_e_apontado(resposta, solto):
    fontes = [RASTREIO, "R$ 1.250,50", "7 dias", "3%"]

    assert sem_origem(resposta, fontes) == [solto]
    motivo, critica = conferir(resposta, fontes)
    assert motivo == SEM_LASTRO and solto in critica


@pytest.mark.parametrize(
    "resposta",
    [
        "Seu reembolso integral foi aprovado!",
        "A indenização está garantida.",
        "Já foi autorizado o estorno do frete.",
        "Vou te reembolsar hoje.",
        "Vamos dar um desconto no próximo frete.",
        "Entendi. A isenção da taxa foi concedida. Algo mais?",
    ],
)
def test_beneficio_prometido_e_barrado(resposta):
    assert conferir(resposta, [resposta])[0] == COMPROMISSO, "nem com lastro uma promessa passa"


@pytest.mark.parametrize(
    "resposta",
    [
        "O chat não aprova indenização.",
        "Se o pedido for aprovado, a indenização sai em até 30 dias.",
        "A indenização é analisada por um atendente.",
        "Não posso garantir o reembolso.",
        "O desconto só é autorizado pela supervisão.",
        "A coleta foi confirmada.",
    ],
)
def test_explicar_a_politica_nao_e_promessa(resposta):
    assert not tem_promessa(resposta)


@pytest.mark.parametrize(
    "link",
    [
        "https://mau.test/x",
        "www.mau.test",
        "[aqui](http://mau.test)",
        "[aqui](//mau.test)",
        "mau.test/login",
        "pague-aqui.com.br",
    ],
)
def test_link_nao_sai_na_resposta_nem_se_estiver_numa_fonte(link):
    motivo, _ = conferir(f"Reagende em {link}.", [link])
    assert motivo == LINK
    assert "mau.test" not in sem_links(f"Reagende em {link} hoje")


@pytest.mark.parametrize(
    ("resposta", "fonte", "passa"),
    [
        ("Peça até as 17:00.", "Pedidos feitos até as 14h", False),
        ("Peça até as 14:00.", "Pedidos feitos até as 14h", True),
        ("Peça até 14h30.", "Pedidos feitos até as 14:30", True),
        ("Respondemos em 48h.", "em até 48 horas", True),
        ("Coletado às 09:00.", "- 14/12/2026 09:00: Coleta realizada", True),
        ("São 7 dias úteis.", "em até 7 dias corridos", False),
        ("São 7 dias.", "em até 7 dias corridos", True),
    ],
)
def test_horario_e_tipo_de_dia_tambem_precisam_de_fonte(resposta, fonte, passa):
    assert (conferir(resposta, [fonte]) is None) is passa
