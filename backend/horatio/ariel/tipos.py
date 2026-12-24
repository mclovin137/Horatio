"""O que o Horatio usa do Ariel, e nada além: a tradução descarta os outros campos da resposta.

Quanto menos chega aqui, menos o modelo lê e menos pode vazar.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, Protocol

Papel = Literal["CLIENTE", "OPERADOR"]
Uf = Literal[
    "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT", "PA",
    "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
]  # fmt: skip


class ArielForaDoAr(Exception):
    """O Ariel não respondeu, ou respondeu algo que não se entende."""


class ArielRecusou(Exception):
    """O Ariel entendeu o pedido e disse não; a mensagem é a dele, feita para o usuário."""


class SessaoDoArielVencida(Exception):
    """A sessão do usuário no Ariel acabou: ele precisa entrar de novo."""


@dataclass(frozen=True)
class UsuarioDoAriel:
    email: str
    papel: Papel


@dataclass(frozen=True)
class Embarque:
    id: int
    chave_cte: str
    previsao: date | None


@dataclass(frozen=True)
class Ocorrencia:
    codigo: int
    em: datetime
    descricao: str


@dataclass(frozen=True)
class Rastreio:
    embarque: Embarque
    estado: str
    atraso: bool
    avaria: bool
    ocorrencias: tuple[Ocorrencia, ...] = ()


@dataclass(frozen=True)
class PedidoDeCotacao:
    origem: str
    destino: str
    peso_kg: int
    cubagem_dm3: int
    valor_da_nota_centavos: int


@dataclass(frozen=True)
class OpcaoDeFrete:
    transportadora: str
    total_centavos: int
    prazo_dias_uteis: int


@dataclass(frozen=True)
class Cotacao:
    id: str
    opcoes: tuple[OpcaoDeFrete, ...]
    criada_em: datetime


class Ariel(Protocol):
    """O Ariel na sessão de um usuário: só enxerga o que ele enxerga."""

    def embarques(self, limite: int = 5) -> list[Embarque]: ...
    def buscar(
        self, *, chave_cte: str | None = None, nota: int | None = None
    ) -> list[Embarque]: ...
    def rastrear(self, embarque: Embarque) -> Rastreio: ...
    def cotar(self, pedido: PedidoDeCotacao) -> Cotacao: ...


# Recebe o id da sessão do Horatio e devolve o Ariel daquela sessão.
AbrirAriel = Callable[[str], Ariel]
