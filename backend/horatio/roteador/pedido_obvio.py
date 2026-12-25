"""O que dá para saber da mensagem sem modelo: qual Ação ela pede, quando o texto já traz tudo.

Um modelo de 7B às vezes lê "onde está a nota 1001?" e pergunta qual é a nota. Aqui só entra o que
não tem outra leitura; no resto, quem decide é o modelo.
"""

import re

RASTREAR = "rastrear_embarque"
LISTAR = "listar_embarques"

_CHAVE = re.compile(r"(?<!\d)\d{44}(?!\d)")
# "nota 1001" e "nota fiscal nº 1001", mas não "nota de R$ 10.000" nem "nota 10.000".
_NOTA = re.compile(
    r"\bnota(?:\s+fiscal)?(?:\s*,?\s*(?:n[ºo°.]{1,2}|n[úu]mero))?\s*:?\s*(\d{1,9})(?![\d.,]*\d)",
    re.IGNORECASE,
)
_MEUS_EMBARQUES = re.compile(
    r"\b(?:quais|onde|cad[êe]|lista\w*|mostr\w+|ver|como|situa[çc][ãa]o|status)\b[^.!?]{0,30}"
    r"\b(?:meus\s+(?:[úu]ltimos\s+)?(?:embarques|fretes|envios)|minhas\s+(?:cargas|entregas))\b",
    re.IGNORECASE,
)
_PESO = re.compile(r"\d\s*(?:kg|quilos?|toneladas?)\b", re.IGNORECASE)
_DE_COTACAO = re.compile(
    r"\bm3\b|m³|metros?\s+c[úu]bicos?|\bcota\w*|\bfrete\b|\bquanto\s+(?:fica|custa|sai|d[áa])\b",
    re.IGNORECASE,
)


def acao_obvia(mensagem: str) -> tuple[str, dict] | None:
    """A Ação e os argumentos, quando a mensagem fala de um embarque só, ou de todos."""
    if chaves := set(_CHAVE.findall(mensagem)):
        return (RASTREAR, {"chave_cte": chaves.pop()}) if len(chaves) == 1 else None
    if notas := set(_NOTA.findall(mensagem)):
        return (RASTREAR, {"nota_fiscal": int(notas.pop())}) if len(notas) == 1 else None
    return (LISTAR, {}) if _MEUS_EMBARQUES.search(mensagem) else None


def pede_cotacao(mensagem: str) -> bool:
    """Peso junto de volume, frete ou preço. Os dados quem extrai é o modelo."""
    return bool(_PESO.search(mensagem) and _DE_COTACAO.search(mensagem))
