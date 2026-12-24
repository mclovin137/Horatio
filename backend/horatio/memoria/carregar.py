"""Carrega a memória de um Cliente do Store no início de cada turno."""

from langgraph.store.base import BaseStore

from horatio.memoria.procedural import ler_preferencias, ler_procedural
from horatio.memoria.store import namespace_episodica
from horatio.memoria.tipos import Episodio, Memorias


def carregar_memorias(
    store: BaseStore,
    usuario_id: str,
    *,
    limite_episodica: int = 3,
    conversa_atual: str | None = None,
) -> Memorias:
    """Os episódios do mais recente para o mais antigo, sem o da Conversa atual, que já está
    inteira nas mensagens, e a procedural completa."""
    episodios = [
        item
        for item in store.search(namespace_episodica(usuario_id), limit=1000)
        if item.key != conversa_atual
    ]
    episodios.sort(key=lambda item: item.value.get("data", ""), reverse=True)
    episodica: list[Episodio] = [
        {
            "acoes": list(item.value.get("acoes", [])),
            "desfecho": item.value.get("desfecho", ""),
            "data": item.value.get("data", ""),
        }
        for item in episodios[:limite_episodica]
    ]
    return {
        "episodica": episodica,
        "procedural": ler_procedural(store, usuario_id),
        "preferencias": ler_preferencias(store, usuario_id),
    }
