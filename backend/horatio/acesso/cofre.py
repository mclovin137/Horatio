"""Cifra o cookie da sessão do Ariel antes de ele ir para o banco.

Quem lê o banco (ou um backup) não consegue usar a sessão de ninguém: a chave
(`CHAVE_DAS_SESSOES`) fica só no ambiente da api e do worker. Trocar a chave invalida as sessões.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

TAMANHO_MINIMO = 32


class ChaveFraca(ValueError):
    """Sem uma chave de verdade, o cookie ficaria legível para quem lê o banco."""


class Cofre:
    def __init__(self, chave: str) -> None:
        if len(chave.strip()) < TAMANHO_MINIMO:
            raise ChaveFraca(
                f"CHAVE_DAS_SESSOES precisa de {TAMANHO_MINIMO} caracteres ou mais. "
                "Gere uma com `horatio gerar-chave`."
            )
        derivada = hashlib.sha256(b"horatio:sessoes:" + chave.strip().encode()).digest()
        self._fernet = Fernet(base64.urlsafe_b64encode(derivada))

    def guardar(self, texto: str) -> str:
        return self._fernet.encrypt(texto.encode()).decode()

    def abrir(self, cifrado: str) -> str | None:
        """None quando foi cifrado com outra chave ou alterado."""
        try:
            return self._fernet.decrypt(cifrado.encode()).decode()
        except InvalidToken:
            return None
