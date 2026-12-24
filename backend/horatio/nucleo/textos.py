"""Pequenos ajustes de texto que mais de um módulo usa."""

import unicodedata


def sem_acento(texto: str) -> str:
    """Minúsculas e sem acento, para comparar palavras."""
    decomposto = unicodedata.normalize("NFD", texto.casefold())
    return "".join(c for c in decomposto if unicodedata.category(c) != "Mn")
