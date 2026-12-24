"""A memória de longo prazo de um Cliente, como o grafo a recebe no início do turno.

Só existe para quem se identificou, e nenhuma parte dela guarda o que o Cliente contou: o
episódio é montado por código, e as preferências falam só da forma de responder.
"""

from typing import TypedDict


class Episodio(TypedDict):
    acoes: list[str]
    desfecho: str
    data: str


class Memorias(TypedDict):
    episodica: list[Episodio]
    procedural: str
    preferencias: list[str]


def memorias_vazias() -> Memorias:
    return {"episodica": [], "procedural": "", "preferencias": []}
