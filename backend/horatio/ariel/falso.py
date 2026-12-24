"""Um Ariel de mentira, com embarques fixos, para testes, evals e o modo demonstração.

Todos os dados são inventados. Cada embarque cobre uma situação: em trânsito, atrasado, com
avaria e entregue. O de id 99 é de outro cliente e nunca aparece.
"""

from datetime import UTC, date, datetime

from horatio.ariel.tipos import (
    Ariel,
    ArielRecusou,
    Cotacao,
    Embarque,
    Ocorrencia,
    OpcaoDeFrete,
    PedidoDeCotacao,
    Rastreio,
    UsuarioDoAriel,
)


def _chave(numero: int) -> str:
    return f"3526120000000000019157001{numero:09d}1{numero:09d}"


CHAVE_EM_TRANSITO = _chave(1)
CHAVE_ATRASADA = _chave(2)
CHAVE_COM_AVARIA = _chave(3)
CHAVE_ENTREGUE = _chave(4)
CHAVE_DE_OUTRO_CLIENTE = _chave(99)

COLETA = Ocorrencia(0, datetime(2026, 12, 14, 9, 0), "Coleta realizada")
TRANSITO = Ocorrencia(1, datetime(2026, 12, 15, 7, 30), "Em trânsito")
RASTREIOS = (
    Rastreio(
        Embarque(1, CHAVE_EM_TRANSITO, date(2026, 12, 22)),
        "EM_TRANSITO",
        False,
        False,
        (COLETA, TRANSITO),
    ),
    Rastreio(
        Embarque(2, CHAVE_ATRASADA, date(2026, 12, 18)),
        "EM_TRANSITO",
        True,
        False,
        (COLETA, TRANSITO, Ocorrencia(2, datetime(2026, 12, 18, 18, 0), "Atraso na entrega")),
    ),
    Rastreio(
        Embarque(3, CHAVE_COM_AVARIA, date(2026, 12, 17)),
        "ENTREGUE",
        False,
        True,
        (
            COLETA,
            TRANSITO,
            Ocorrencia(3, datetime(2026, 12, 17, 10, 0), "Avaria na carga"),
            Ocorrencia(5, datetime(2026, 12, 17, 14, 20), "Entrega realizada"),
        ),
    ),
    Rastreio(
        Embarque(4, CHAVE_ENTREGUE, date(2026, 12, 16)),
        "ENTREGUE",
        False,
        False,
        (COLETA, TRANSITO, Ocorrencia(5, datetime(2026, 12, 16, 11, 5), "Entrega realizada")),
    ),
)
NOTAS = {1001: 1, 1002: 2, 1003: 3, 1004: 4}


class ArielFalso:
    """`erro`, se houver, é levantado em toda chamada."""

    def __init__(self, erro: Exception | None = None) -> None:
        self.erro = erro
        self.cotacoes: list[PedidoDeCotacao] = []

    def embarques(self, limite: int = 5) -> list[Embarque]:
        self._falhar()
        return [r.embarque for r in RASTREIOS][:limite]

    def buscar(self, *, chave_cte: str | None = None, nota: int | None = None) -> list[Embarque]:
        self._falhar()
        numero = NOTAS.get(nota) if nota is not None else None
        return [
            r.embarque
            for r in RASTREIOS
            if r.embarque.chave_cte == chave_cte or r.embarque.id == numero
        ]

    def rastrear(self, embarque: Embarque) -> Rastreio:
        self._falhar()
        for rastreio in RASTREIOS:
            if rastreio.embarque.id == embarque.id:
                return rastreio
        raise ArielRecusou("embarque não encontrado")

    def cotar(self, pedido: PedidoDeCotacao) -> Cotacao:
        self._falhar()
        self.cotacoes.append(pedido)
        base = 5_000 + 90 * pedido.peso_kg + pedido.valor_da_nota_centavos // 200
        opcoes = (
            OpcaoDeFrete("Transportadora Aurora", base, 5),
            OpcaoDeFrete("Rota Leste Cargas", base * 13 // 10, 3),
        )
        if pedido.origem == "AC":  # a rota que ninguém atende
            opcoes = ()
        return Cotacao("00000000-0000-0000-0000-000000000001", opcoes, datetime.now(UTC))

    def _falhar(self) -> None:
        if self.erro:
            raise self.erro


CLIENTE = UsuarioDoAriel("cliente@horatio.test", "CLIENTE")
OPERADOR = UsuarioDoAriel("operador@horatio.test", "OPERADOR")
SENHA_DE_DEMONSTRACAO = "demonstracao"


def entrar_na_demonstracao(email: str, senha: str) -> tuple[str, UsuarioDoAriel] | None:
    """Os dois usuários do modo demonstração, que só existe com `MODELOS_FALSOS=true`."""
    for usuario in (CLIENTE, OPERADOR):
        if (email, senha) == (usuario.email, SENHA_DE_DEMONSTRACAO):
            return "demonstracao", usuario
    return None


def abrir_falso(_sessao_id: str) -> Ariel:
    return ArielFalso()
