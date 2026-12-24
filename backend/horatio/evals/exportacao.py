"""Leva os casos revisados na central para CSVs no formato dos goldens.

Vão para uma pasta à parte, e não para `dados/`, porque juntar é uma decisão: a calibração do juiz
depende de aprovadas e reprovadas em equilíbrio. Cada resposta julgada vira uma linha de
`rotulos_humanos.csv`; quando quem revisou apontou o documento certo, vira também uma de
`golden_rag.csv`.
"""

import csv
from pathlib import Path

from horatio.conversas.revisao import CasoRevisado

ROTULOS = ("mensagem", "resposta", "rotulo", "critica", "revisado")
PERGUNTAS = ("pergunta", "documento_esperado", "resposta_referencia", "origem")


def exportar(casos: list[CasoRevisado], pasta: Path) -> dict[str, int]:
    """Reescreve os dois arquivos e devolve quantas linhas cada um tem."""
    rotulos = [(c.pergunta, c.resposta, c.veredito.capitalize(), c.critica, "sim") for c in casos]
    perguntas = [(c.pergunta, c.documento, c.resposta_certa, "real") for c in casos if c.documento]
    pasta.mkdir(parents=True, exist_ok=True)
    for nome, cabecalho, linhas in (
        ("rotulos_humanos.csv", ROTULOS, rotulos),
        ("golden_rag.csv", PERGUNTAS, perguntas),
    ):
        with (pasta / nome).open("w", encoding="utf-8", newline="") as arquivo:
            escritor = csv.writer(arquivo, lineterminator="\n")
            escritor.writerow(cabecalho)
            escritor.writerows(linhas)
    return {"rotulos_humanos.csv": len(rotulos), "golden_rag.csv": len(perguntas)}
