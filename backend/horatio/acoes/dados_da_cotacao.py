"""Confere se o Cliente disse mesmo o peso, o volume e o valor da nota antes de cotar.

Um modelo pequeno preenche o que falta: a uma "geladeira" ele dá peso, volume e valor, e o Cliente
recebe um preço que não é o dele. Aqui só se aceita o número que está nas mensagens do Cliente, ou
que sai delas por multiplicação ("10 caixas de 20 kg", "2 x 1 x 1 m").
"""

import re
from collections.abc import Sequence
from itertools import combinations
from math import prod

MAXIMO_DE_NUMEROS = 12  # os mais recentes; limita as combinações
TOLERANCIA = 0.01

_POR_EXTENSO = {
    "meia tonelada": "500",
    "uma tonelada": "1000",
    "um metro": "1 metro",
    **{
        palavra: str(numero)
        for numero, palavra in enumerate(
            "dois três quatro cinco seis sete oito nove dez".split(), start=2
        )
    },
    "duas": "2",
    "tres": "3",
    "vinte": "20",
    "trinta": "30",
    "cinquenta": "50",
    "cem": "100",
    "duzentos": "200",
    "trezentos": "300",
    "quinhentos": "500",
}
_PALAVRAS = re.compile(rf"\b(?:{'|'.join(_POR_EXTENSO)})\b", re.IGNORECASE)
_MIL_SOZINHO = re.compile(r"(?<!\d\s)(?<!\d)\bmil\b", re.IGNORECASE)
_NUMERO = re.compile(
    r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)(?!\d)\s*(mil\b|k\b|ton\w*|t\b)?",
    re.IGNORECASE,
)


def o_que_faltou_dizer(
    ditas: Sequence[str], *, peso_kg: float, volume_m3: float, valor_da_nota: float
) -> list[str]:
    """Os dados que o modelo preencheu e que não estão em nenhuma mensagem do Cliente."""
    possiveis = _possiveis([n for texto in ditas for n in _numeros(texto)])
    # O volume também pode ter sido dito em litros ou decímetros (mil) e em centímetros (milhão).
    volumes = [valor / escala for valor in possiveis for escala in (1, 1e3, 1e6)]
    conferidos = (
        ("o peso em kg", peso_kg, possiveis, 1),
        ("o volume em metros cúbicos", volume_m3, volumes, 0),
        ("o valor da nota em reais", valor_da_nota, possiveis, 0),
    )
    return [
        nome
        for nome, valor, aceitos, folga in conferidos
        if not any(abs(valor - a) <= max(TOLERANCIA * a, folga * (a % 1 > 0)) for a in aceitos)
    ]


def _numeros(texto: str) -> list[float]:
    texto = _PALAVRAS.sub(lambda m: _POR_EXTENSO[m[0].lower()], texto)
    texto = _MIL_SOZINHO.sub("1000", texto)
    achados = []
    for escrito, unidade in _NUMERO.findall(texto):
        if "," in escrito or re.fullmatch(r"\d{1,3}(?:\.\d{3})+", escrito):
            escrito = escrito.replace(".", "").replace(",", ".")
        achados.append(float(escrito) * (1000 if unidade else 1))
    return achados


def _possiveis(numeros: list[float]) -> list[float]:
    recentes = numeros[-MAXIMO_DE_NUMEROS:]
    return [prod(grupo) for quantos in (1, 2, 3) for grupo in combinations(recentes, quantos)]
