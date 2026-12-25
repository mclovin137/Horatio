import pytest

from horatio.roteador.pedido_obvio import LISTAR, RASTREAR, acao_obvia, pede_cotacao

CHAVE = "3" * 44


@pytest.mark.parametrize(
    ("mensagem", "acao"),
    [
        ("Cadê a nota 1001?", (RASTREAR, {"nota_fiscal": 1001})),
        ("a nota fiscal nº 77, chegou?", (RASTREAR, {"nota_fiscal": 77})),
        ("NOTA FISCAL número 5", (RASTREAR, {"nota_fiscal": 5})),
        (f"status do {CHAVE}", (RASTREAR, {"chave_cte": CHAVE})),
        ("me mostra minhas cargas", (LISTAR, {})),
        ("Onde estão os meus embarques?", (LISTAR, {})),
        ("tem alguma carga minha atrasada?", (LISTAR, {})),
        ("cadê minha carga?", (LISTAR, {})),
        ("minha carga chegou quebrada, e agora?", None),
        ("qual a regra para carga atrasada?", None),
        ("a nota é de R$ 10.000", None),
        ("nota 10.000", None),
        ("nota de 500 reais", None),
        ("compare a nota 10 com a nota 11", None),
        ("quem paga o seguro dos meus embarques?", None),
        ("preciso da nota fiscal para coletar?", None),
    ],
)
def test_acao_obvia(mensagem, acao):
    assert acao_obvia(mensagem) == acao


@pytest.mark.parametrize(
    ("mensagem", "sim"),
    [
        ("cota 300 kg de MG para BA", True),
        ("são 20 quilos e 0,1 m³", True),
        ("quero cotar um frete para Minas", True),
        ("preciso de uma cotação", True),
        ("como funciona a cotação?", False),
        ("qual o peso máximo por volume?", False),
        ("quanto custa a reentrega?", False),
    ],
)
def test_pede_cotacao(mensagem, sim):
    assert pede_cotacao(mensagem) is sim
