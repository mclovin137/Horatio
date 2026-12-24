"""Roteador: uma Choice ao Jev (regras/roteador.yaml) que decide o caminho do grafo.

O Jev recebe a mensagem, a última resposta do chatbot (sem ela, "sim, pode fazer" não tem
intenção) e um resumo dos últimos episódios do Cliente (sem ele, "meu último problema
continua" também não).

O óbvio não gasta modelo: ver `pedido_obvio.py`. Um pedido claro por uma pessoa também sai por
regra, antes do decisor.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast, get_args

from horatio.nucleo.jev import ClienteJev, RespostaChoice, RespostasJev
from horatio.regras import PerguntaDeEscolha, Regras, carregar_regras
from horatio.roteador.pedido_obvio import acao_obvia, pede_cotacao

Intencao = Literal["duvida", "transacao", "quer_humano"]
INTENCOES: tuple[Intencao, ...] = get_args(Intencao)

REGRAS = carregar_regras("roteador", Regras[PerguntaDeEscolha])
if tuple(REGRAS.regras["intencao"].opcoes) != INTENCOES:
    raise ValueError(f"regras/roteador.yaml precisa das opções {INTENCOES}, nesta ordem")


@dataclass(frozen=True)
class Roteamento:
    intencao: Intencao
    confianca: float
    probabilidades: dict[str, float]
    respostas: RespostasJev


def resumir_episodios(episodios: Sequence[Mapping[str, Any]], *, limite: int = 3) -> str:
    """Um episódio por linha, com o desfecho, para o estado do Jev."""
    linhas = []
    for episodio in episodios[:limite]:
        acoes = ", ".join(episodio.get("acoes", [])) or "nenhuma Ação"
        linhas.append(f"{acoes} (desfecho: {episodio.get('desfecho', '')})")
    return "\n".join(linhas) or "sem Conversas anteriores"


_PEDE_PESSOA = re.compile(
    r"\b(?:quero|queria|preciso|posso|gostaria de|me passa|me passe|chama|chame)\b[^.!?]{0,30}"
    r"\b(?:atendente|humano|pessoa de verdade|algu[ée]m de verdade)\b",
    re.IGNORECASE,
)


def intencao_obvia(mensagem: str) -> Intencao | None:
    if _PEDE_PESSOA.search(mensagem):
        return "quer_humano"
    return "transacao" if acao_obvia(mensagem) or pede_cotacao(mensagem) else None


def rotear(
    jev: ClienteJev,
    mensagem: str,
    *,
    episodios: Sequence[Mapping[str, Any]] = (),
    ultima_resposta: str = "",
) -> Roteamento:
    if obvia := intencao_obvia(mensagem):
        probabilidades = {i: float(i == obvia) for i in INTENCOES}
        escolha = RespostaChoice(obvia, 1.0, probabilidades)
        return Roteamento(obvia, 1.0, probabilidades, RespostasJev(choices={"intencao": escolha}))
    estado = {
        "mensagem_do_cliente": mensagem,
        "ultima_resposta_do_chatbot": ultima_resposta or "(início da Conversa)",
        "conversas_anteriores": resumir_episodios(episodios),
    }
    escolha = jev.perguntar(estado, REGRAS.perguntas())
    intencao = escolha.choices["intencao"]
    if intencao.escolha not in INTENCOES:
        raise ValueError(f"Intenção desconhecida devolvida pelo Jev: {intencao.escolha}")
    return Roteamento(
        intencao=cast(Intencao, intencao.escolha),
        confianca=intencao.confianca,
        probabilidades=dict(intencao.probabilidades),
        respostas=escolha,
    )
