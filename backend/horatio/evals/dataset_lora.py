"""O dataset do fine-tuning: respostas que uma pessoa aprovou, no formato de conversa.

LoRA ensina forma (tom, tamanho, citar a fonte), e não fatos: por isso só entram respostas
aprovadas, e as que uma pessoa corrigiu entram com a resposta certa. O texto já foi conferido e
mascarado na revisão, e é mascarado de novo aqui.
"""

import json
import random
from collections.abc import Sequence
from pathlib import Path

from horatio.conversas.revisao import CasoRevisado, esconder

SISTEMA = (
    "Você é o Horatio, assistente de atendimento de uma operação de fretes. Responda em português "
    "do Brasil, com frases curtas e tom cordial, só com base no que foi consultado."
)
MINIMO = 100


def exemplo(caso: CasoRevisado) -> dict | None:
    resposta = caso.resposta if caso.veredito == "aprovada" else caso.resposta_certa
    if not resposta:
        return None
    return {
        "messages": [
            {"role": "system", "content": SISTEMA},
            {"role": "user", "content": esconder(caso.pergunta)},
            {"role": "assistant", "content": esconder(resposta)},
        ]
    }


def exportar(
    casos: Sequence[CasoRevisado], pasta: Path, *, validacao: float = 0.1, seed: int = 42
) -> dict[str, int]:
    """Grava `treino.jsonl` e `validacao.jsonl` e devolve quantos exemplos cada um tem. Perguntas
    iguais entram uma vez só: repetidas nos dois lados, a validação mediria memória."""
    unicos = {e["messages"][1]["content"].casefold(): e for c in casos if (e := exemplo(c))}
    exemplos = list(unicos.values())
    random.Random(seed).shuffle(exemplos)
    corte = max(1, round(len(exemplos) * validacao)) if len(exemplos) > 1 else 0
    partes = {"validacao.jsonl": exemplos[:corte], "treino.jsonl": exemplos[corte:]}
    pasta.mkdir(parents=True, exist_ok=True)
    for nome, linhas in partes.items():
        conteudo = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in linhas)
        (pasta / nome).write_text(conteudo, encoding="utf-8")
    return {nome: len(linhas) for nome, linhas in partes.items()}
