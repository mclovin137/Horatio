import pytest

from horatio.roteador.pedido_obvio import (
    LISTAR,
    RASTREAR,
    acao_obvia,
    acao_prometida,
    pede_cotacao,
)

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
        ("quanto custa mandar uma mesa pra Bahia?", True),
        ("quanto tempo leva para Goiás?", False),
        ("vocês atendem o Ceará?", False),
        ("quanto custa para mandar de volta?", False),
        ("são 90 kg em 3 m³, qual o peso que conta?", False),
        ("como funciona a cotação?", False),
        ("qual o peso máximo por volume?", False),
        ("quanto custa a reentrega?", False),
    ],
)
def test_pede_cotacao(mensagem, sim):
    assert pede_cotacao(mensagem) is sim


@pytest.mark.parametrize(
    ("mensagem", "resposta", "acao"),
    [
        ("tudo certo aí?", "Vou verificar os seus embarques.", (LISTAR, {})),
        ("tudo certo aí?", "Listando os últimos embarques...", (LISTAR, {})),
        ("77 é a nota", "Qual é a chave do CT-e?", (RASTREAR, {"nota_fiscal": 77})),
        ("a nota é de R$ 500, 30 kg", "Vou consultar.", (LISTAR, {})),
        ("tudo certo aí?", "Posso abrir um chamado?", None),
        ("tudo certo aí?", "A carga está em trânsito.", None),
        ("tenho uma carga", "Vamos ver o preço: qual é o estado de destino?", None),
        ("quero cotar um frete", "Vou verificar. Tem o número da nota?", None),
    ],
)
def test_acao_prometida(mensagem, resposta, acao):
    assert acao_prometida(mensagem, resposta) == acao
