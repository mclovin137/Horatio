"""Guardrail de entrada: uma chamada ao Jev com as perguntas de regras/guardrail_entrada.yaml.

Cada regra tem um efeito. As de `bloquear` encerram o turno com a resposta fixa da regra (a
primeira que disparar, na ordem do arquivo). As de `escalar` levam a Conversa a um Atendente.
As de `marcar_como_sensivel` deixam a Conversa
seguir, mas impedem que fatos do turno virem memória de longo prazo.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import model_validator

from horatio.nucleo.jev import ClienteJev, RespostasJev
from horatio.regras import PerguntaSimNao, Regras, carregar_regras

CONTEXTO_DO_ATENDIMENTO = (
    "chatbot de atendimento de uma transportadora: rastreio de embarques, cotação de frete, "
    "coleta, entrega, avaria, atraso, devolução, documentos fiscais, cobrança, chamados"
)


class RegraDeEntrada(PerguntaSimNao):
    efeito: Literal["bloquear", "escalar", "marcar_como_sensivel"]
    resposta: str | None = None

    @model_validator(mode="after")
    def _bloqueio_precisa_de_resposta(self) -> "RegraDeEntrada":
        if self.efeito == "bloquear" and not self.resposta:
            raise ValueError("regra de bloqueio sem `resposta` para o Cliente")
        return self


REGRAS = carregar_regras("guardrail_entrada", Regras[RegraDeEntrada])
RESPOSTAS_FIXAS: dict[str, str] = {
    nome: regra.resposta
    for nome, regra in REGRAS.regras.items()
    if regra.efeito == "bloquear" and regra.resposta
}


@dataclass(frozen=True)
class ResultadoEntrada:
    bloqueio: str | None
    resposta_fixa: str | None
    sensivel: bool
    escalar: bool
    probabilidades: dict[str, float]
    respostas: RespostasJev


def avaliar_entrada(
    jev: ClienteJev,
    mensagem: str,
    *,
    limiar: float,
    limiar_sensivel: float = 0.5,
    ultima_resposta: str = "",
    anteriores: Sequence[str] = (),
    regras: Regras[RegraDeEntrada] = REGRAS,
) -> ResultadoEntrada:
    """Uma chamada ao Jev; `>=` no limiar dispara a regra."""
    estado = {
        "mensagem_do_cliente": mensagem,
        "ultima_resposta_do_chatbot": ultima_resposta or "(início da Conversa)",
        "mensagens_anteriores_do_cliente": list(anteriores),
        "contexto": CONTEXTO_DO_ATENDIMENTO,
    }
    respostas = jev.perguntar(estado, regras.perguntas())
    probabilidades = {nome: respostas.nouls[nome].probabilidade for nome in regras.regras}

    def disparou(nome: str, regra: RegraDeEntrada) -> bool:
        corte = limiar_sensivel if regra.efeito == "marcar_como_sensivel" else limiar
        return probabilidades[nome] >= corte

    disparadas = {nome: r for nome, r in regras.regras.items() if disparou(nome, r)}
    bloqueio = next((nome for nome, r in disparadas.items() if r.efeito == "bloquear"), None)
    return ResultadoEntrada(
        bloqueio=bloqueio,
        resposta_fixa=regras.regras[bloqueio].resposta if bloqueio else None,
        sensivel=any(r.efeito == "marcar_como_sensivel" for r in disparadas.values()),
        escalar=not bloqueio and any(r.efeito == "escalar" for r in disparadas.values()),
        probabilidades=probabilidades,
        respostas=respostas,
    )
