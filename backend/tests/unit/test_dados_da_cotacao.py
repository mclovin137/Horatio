"""A cotação só sai com o que o Cliente disse."""

import pytest

from horatio.acoes.dados_da_cotacao import o_que_faltou_dizer

PESO, VOLUME, VALOR = "o peso em kg", "o volume em metros cúbicos", "o valor da nota em reais"


@pytest.mark.parametrize(
    ("ditas", "peso", "volume", "valor", "faltou"),
    [
        (["500 kg, 2 m³, nota de R$ 10.000,00"], 500, 2, 10000, []),
        (["500 kg", "são 2 m³", "a nota é de 10 mil reais"], 500, 2, 10000, []),
        (["80 kg, 0,3 m³, mercadoria de 2500 reais"], 80, 0.3, 2500, []),
        (["80 kg, 0.3 m3 e 2.500 reais"], 80, 0.3, 2500, []),
        (["duas toneladas, dez metros cúbicos, nota de cinco mil"], 2000, 10, 5000, []),
        (["meia tonelada, um metro cúbico, mil reais"], 500, 1, 1000, []),
        (["10 caixas de 20 kg, 2 x 1 x 1,5 m, R$ 900"], 200, 3, 900, []),
        (["12,5 kg, 40x30x20 cm, 300 reais"], 13, 0.024, 300, []),
        (
            ["quero levar uma geladeira de Goiás até São Paulo"],
            50,
            0.5,
            1000,
            [PESO, VOLUME, VALOR],
        ),
        (["500 kg de SP para GO"], 500, 0, 0, [VOLUME, VALOR]),
        (["500 kg e 2 m³"], 500, 2, 3000, [VALOR]),
        ([], 1, 1, 1, [PESO, VOLUME, VALOR]),
    ],
)
def test_o_que_faltou_dizer(ditas, peso, volume, valor, faltou):
    achado = o_que_faltou_dizer(ditas, peso_kg=peso, volume_m3=volume, valor_da_nota=valor)
    assert achado == faltou
