"""Reconhece a resposta que fala em consultar sem ter consultado nada.

Um modelo de 7B às vezes escreve "vou verificar, aguarde" e encerra o turno: o Cliente espera por
algo que não vem. Ou pede o número da nota, quando bastava listar os embarques dele. Só se olha o
texto do próprio modelo, e só quando nenhuma Ação rodou no turno.
"""

import re

_PROMETE = re.compile(
    r"\b(?:vou|vamos|irei|iremos)\s+(?:verificar|consultar|rastrear|conferir|checar|olhar|"
    r"localizar|buscar|listar|ver)\b"
    r"|\baguarde\b|\bum\s+(?:momento|instante|minuto)\b",
    re.IGNORECASE,
)
_PEDE_QUAL = re.compile(
    r"\bn[úu]mero\s+(?:da|de|do)\s+(?:sua\s+)?(?:nota|ct-?e|embarque)\b|\bchave\s+(?:do|de)\s+ct-?e\b"
    r"|\bqual\s+(?:embarque|carga|frete|nota)\b",
    re.IGNORECASE,
)

COBRANCA = (
    "Nenhuma Ação rodou, e o Cliente só recebe o que você escrever agora: não diga que vai "
    "verificar. Chame a Ação já. Se ele disse o número da nota ou a chave, use rastrear_embarque. "
    "Se não disse qual embarque, use listar_embarques, sem pedir o número. Se a pergunta é sobre "
    "uma regra, use consultar_base_de_conhecimento. Se falta um dado para cotar, pergunte só ele."
)


def pede_qual_embarque(resposta: str) -> bool:
    return bool(_PEDE_QUAL.search(resposta))


def so_promete(resposta: str) -> bool:
    return bool(_PROMETE.search(resposta)) or pede_qual_embarque(resposta)
