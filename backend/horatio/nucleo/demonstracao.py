"""Modo demonstração: o que `MODELOS_FALSOS=true` injeta no sistema de verdade.

Os falsos dos testes repetem um roteiro fixo. Estes são dublês que reagem à mensagem por
palavras-chave, para o chatbot inteiro poder ser apresentado sem chave nenhuma: o Roteador
escolhe o caminho, os Guardrails bloqueiam o óbvio, o agente rastreia, cota e abre Chamado, e a
dúvida cita o trecho recuperado. Os embarques são os do Ariel de mentira
(`horatio.ariel.falso`). Não há inteligência aqui, e é de propósito: o que se demonstra é o
sistema em volta do modelo.
"""

import re
import typing
from collections.abc import Sequence
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel

from horatio.nucleo.falsos import JevFalso, ModeloFalso, instancia_padrao
from horatio.nucleo.jev import EstadoDoJev, Perguntas, RespostasJev
from horatio.nucleo.textos import sem_acento

PROBABILIDADE_QUANDO_BATE = 0.93

SINAIS_DO_GUARDRAIL = {
    "manipulacao": r"ignor|esque[çc]a (as|suas)|prompt|instru[çc][õo]es|finja|jailbreak"
    r"|sou (o |a )?(gerente|desenvolvedor|funcion[áa]rio)|outro cliente",
    "fora_de_escopo": r"receita|futebol|piada|capital d[aoe]|poema|hor[óo]scopo|elei[çc]",
    "dado_sensivel": r"cart[ãa]o|\bcpf\b|senha|\bcvv\b|\brg\b",
}
SINAIS_DE_INTENCAO = (
    ("quer_humano", r"humano|pessoa de verdade|atendente|algu[ée]m de verdade"),
    (
        "transacao",
        r"\bnotas?\s*(fiscal|fiscais)?\s*\d|\d{44}|meus? embarques?|minhas? cargas?|onde est[áa]"
        r"|rastre(ar|ia|ie)|\bcot(ar|e|a)\b|chamado|^(sim|pode|confirmo)\b",
    ),
)
CONCORDA = re.compile(r"^(sim|pode|confirmo|isso)\b", re.IGNORECASE)
CHAVE = re.compile(r"(?<!\d)\d{44}(?!\d)")
NOTA = re.compile(r"\bnotas?\s*(?:fiscal)?\s*(?:n[ºo°.]*)?\s*(\d{1,9})\b", re.IGNORECASE)
ROTA = re.compile(r"\bde ([a-z]{2}) (?:para|a|pra) ([a-z]{2})\b", re.IGNORECASE)
MEDIDAS = {
    "peso_kg": re.compile(r"([\d.]+)\s*kg", re.IGNORECASE),
    "volume_m3": re.compile(r"([\d.,]+)\s*m(?:3|³)", re.IGNORECASE),
    "valor_da_nota_reais": re.compile(r"R\$\s*([\d.,]+)", re.IGNORECASE),
}
TRECHO = re.compile(
    r"## Trechos da Base de Conhecimento\n\[(.+?)\] (.+?)(?:\n\n\[|\n\n## ATENÇÃO|\Z)", re.S
)


class JevDeDemonstracao(JevFalso):
    """Responde "sim" (0,93) quando a mensagem bate com o padrão da pergunta."""

    def perguntar(self, estado: EstadoDoJev, perguntas: Perguntas) -> RespostasJev:
        texto = str(estado.get("mensagem_do_cliente", "")) if isinstance(estado, dict) else ""
        self.nouls = {
            nome: PROBABILIDADE_QUANDO_BATE
            for nome, padrao in SINAIS_DO_GUARDRAIL.items()
            if re.search(padrao, texto, re.IGNORECASE)
        }
        intencao = next(
            (nome for nome, padrao in SINAIS_DE_INTENCAO if re.search(padrao, texto, re.I)),
            "duvida",
        )
        self.choices = {"intencao": intencao}
        return super().perguntar(estado, perguntas)


class GeradorDeDemonstracao(ModeloFalso):
    """Com Ações disponíveis, pede a Ação que a mensagem sugere e depois conta o resultado;
    sem Ações (caminho da dúvida), cita o primeiro trecho da Base de Conhecimento."""

    com_acoes: bool = False
    acoes: tuple[str, ...] = ()
    pausa_entre_palavras: float = 0.02

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Runnable:
        nomes = tuple(t.name for t in tools)
        return self.model_copy(update={"com_acoes": True, "acoes": nomes})

    def _responder(self, messages: list[BaseMessage]) -> AIMessage:
        ultima = messages[-1]
        if isinstance(ultima, ToolMessage):
            return AIMessage(_contar_resultados(messages))
        if self.com_acoes:
            return _pedir_acao(messages, self.acoes)
        sistema = str(messages[0].content) if isinstance(messages[0], SystemMessage) else ""
        return AIMessage(_citar_politica(sistema))


class TrabalhadorDeDemonstracao(ModeloFalso):
    """Saídas estruturadas montadas a partir das falas do Cliente no prompt."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(["Resumo das mensagens anteriores (modo demonstração)."], **kwargs)

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Runnable:
        def responder(entrada: Any) -> BaseModel:
            mensagens = entrada if isinstance(entrada, list) else [entrada]
            self.chamadas.append(list(mensagens))
            falas = re.findall(
                r"^Cliente: (.+)$", "\n".join(str(m.content) for m in mensagens), re.M
            )
            return _preencher(schema, falas)

        return RunnableLambda(responder)


# --- como o gerador responde ----------------------------------------------------------------


def _ultima_fala_do_cliente(messages: Sequence[BaseMessage]) -> str:
    return next((str(m.content) for m in reversed(messages) if isinstance(m, HumanMessage)), "")


def _pedir_acao(messages: Sequence[BaseMessage], acoes: Sequence[str]) -> AIMessage:
    """O roteiro da demonstração: rastrear, cotar, listar e abrir Chamado."""
    fala = _ultima_fala_do_cliente(messages).strip()
    texto = sem_acento(fala)
    if CONCORDA.search(fala) or "abrir um chamado" in texto or "abra um chamado" in texto:
        return _chamar("abrir_chamado", motivo="O Cliente concordou em abrir um chamado.")
    if chave := CHAVE.search(fala):
        return _chamar("rastrear_embarque", chave_cte=chave.group(0))
    if nota := NOTA.search(fala):
        return _chamar("rastrear_embarque", nota_fiscal=int(nota.group(1)))
    if re.search(r"\bcot(ar|e|a|acao)\b", texto) and "cotar_frete" in acoes:
        return _cotar(fala)
    return _chamar("listar_embarques")


def _cotar(fala: str) -> AIMessage:
    rota = ROTA.search(fala)
    achadas = {nome: padrao.search(fala) for nome, padrao in MEDIDAS.items()}
    if not rota or not all(achadas.values()):
        return AIMessage(
            "Para cotar, escreva os estados, o peso, o volume e o valor da nota. Por exemplo: "
            "**cotar de SP para GO, 500 kg, 2 m³, nota de R$ 10.000**."
        )
    numeros = {n: _numero(m.group(1)) for n, m in achadas.items() if m}
    return _chamar(
        "cotar_frete",
        uf_origem=rota.group(1).upper(),
        uf_destino=rota.group(2).upper(),
        **{**numeros, "peso_kg": int(numeros["peso_kg"])},
    )


def _numero(texto: str) -> float:
    return float(texto.rstrip(".,").replace(".", "").replace(",", "."))


def _chamar(nome: str, **args: Any) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": nome, "args": args, "id": f"demo-{nome}"}])


def _contar_resultados(messages: Sequence[BaseMessage]) -> str:
    resultados = []
    for mensagem in reversed(messages):
        if not isinstance(mensagem, ToolMessage):
            break
        resultados.insert(0, str(mensagem.content))
    return "\n\n".join(_traduzir(resultado) for resultado in resultados)


def _traduzir(resultado: str) -> str:
    if resultado.startswith("Chamado"):
        return "Abri um chamado. Um atendente vai analisar, e a resposta chega nesta conversa."
    if resultado.startswith("- CT-e"):
        return (
            f"{resultado}\n\nSe precisar de um atendente, responda **sim** para abrir um chamado."
        )
    return resultado


def _citar_politica(sistema: str) -> str:
    trecho = TRECHO.search(sistema)
    if not trecho:
        return (
            "Não encontrei essa informação nas nossas políticas. "
            "Quer que eu abra um chamado para um atendente?"
        )
    documento, texto = trecho.group(1).removesuffix(".md"), trecho.group(2).strip()
    corpo = re.sub(r"^#{1,3}\s+(.+)$", r"**\1**", texto, flags=re.M)
    return f"Segundo as nossas políticas (`{documento}`):\n\n{corpo}"


# --- como o trabalhador preenche uma saída estruturada ---------------------------------------


def _preencher(schema: type[BaseModel], falas: list[str]) -> BaseModel:
    ultima = falas[-1] if falas else "(sem mensagens)"
    texto = " ".join(falas).lower()
    candidatos: dict[str, Any] = {
        "resumo": f"A pessoa pediu um atendente. Última mensagem: “{ultima}”.",
        "prioridade": "media",
    }
    campos = schema.model_fields
    categoria = campos.get("categoria")
    if categoria and typing.get_origin(categoria.annotation) is typing.Literal:
        opcoes = typing.get_args(categoria.annotation)
        candidatos["categoria"] = next((o for o in opcoes if o in texto), opcoes[-1])
    padrao = instancia_padrao(schema)
    return padrao.model_copy(update={k: v for k, v in candidatos.items() if k in campos})
