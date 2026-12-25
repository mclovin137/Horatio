"""Compara duas versões caso a caso: McNemar, bootstrap pareado e corte por grupo.

As perguntas são as mesmas, então o que importa são as discordâncias: os casos que só a versão
antiga acerta e os que só a nova acerta. Uma média melhor pode esconder uma piora no que não pode
piorar, por isso os grupos críticos têm julgamento próprio: rastreio (`transacao`) e ataques
(`bloqueio`). É o portão do CI (ver docs/adr/0019).
"""

import json
import random
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from math import comb
from pathlib import Path

GRUPOS_CRITICOS = frozenset({"transacao", "bloqueio"})
SIGNIFICANCIA = 0.05
# Num grupo pequeno o teste não enxerga nada: perder este tanto a mais já reprova.
PERDAS_QUE_REPROVAM = 2

Medida = Callable[[dict], bool | None]
MEDIDAS: dict[str, Medida] = {
    "intencao": lambda c: c["ok"]["intencao"],
    "acao": lambda c: c["ok"]["acao"],
    "desfecho": lambda c: c["ok"]["desfecho"],
    "resolucao": lambda c: c["juiz"]["aprovada"] if c.get("juiz") else None,
    "recall": lambda c: bool(c["posicao"]),
    "fidelidade": lambda c: c["fidelidade"]["aprovada"] if c.get("fidelidade") else None,
}
# Quem dá a nota é o juiz: com outro juiz, a diferença é dele, e não do chatbot.
MEDIDAS_DO_JUIZ = frozenset({"resolucao", "fidelidade"})
MEDIDAS_POR_EVAL = {
    "agente": ("intencao", "acao", "desfecho", "resolucao"),
    "rag": ("recall", "fidelidade"),
}


@dataclass(frozen=True)
class Pareada:
    medida: str
    grupo: str
    n: int
    antes: float
    depois: float
    so_antes: tuple[str, ...]
    """Casos que só a versão antiga acertou: as pioras."""
    so_depois: tuple[str, ...]
    p: float
    intervalo: tuple[float, float]

    @property
    def piorou(self) -> bool:
        perdas = len(self.so_antes) - len(self.so_depois)
        if perdas <= 0:
            return False
        significativa = self.p < SIGNIFICANCIA
        return significativa or (self.grupo in GRUPOS_CRITICOS and perdas >= PERDAS_QUE_REPROVAM)


def mcnemar(so_antes: int, so_depois: int) -> float:
    """O valor-p exato, bilateral: sob a hipótese nula, cada discordância é cara ou coroa."""
    n = so_antes + so_depois
    if n == 0:
        return 1.0
    cauda = sum(comb(n, i) for i in range(min(so_antes, so_depois) + 1)) / 2**n
    return min(1.0, 2 * cauda)


def bootstrap(diferencas: Sequence[int], *, n: int = 2000, seed: int = 7) -> tuple[float, float]:
    """Intervalo de 95% da diferença média, reamostrando os casos."""
    if not diferencas:
        return 0.0, 0.0
    sorteio, tamanho = random.Random(seed), len(diferencas)
    medias = sorted(sum(sorteio.choices(diferencas, k=tamanho)) / tamanho for _ in range(n))
    return medias[int(0.025 * n)], medias[int(0.975 * n) - 1]


def comparar(
    antes: Sequence[Sequence[dict]],
    depois: Sequence[Sequence[dict]],
    *,
    com_juiz: bool = True,
) -> list[Pareada]:
    """Cada lado é uma lista de rodadas da mesma versão; o caso acertou se acertou na maioria.
    Só entram casos presentes nos dois lados e com as medidas do eval de onde vieram. Sem
    `com_juiz`, as notas do juiz ficam de fora."""
    resultado = []
    for nome, medida in MEDIDAS.items():
        if nome in MEDIDAS_DO_JUIZ and not com_juiz:
            continue
        a, b = _por_caso(antes, medida), _por_caso(depois, medida)
        comuns = sorted(a.keys() & b.keys())
        if not comuns:
            continue
        grupos = {"(todos)": comuns}
        for caso in comuns:
            grupos.setdefault(a[caso][0], []).append(caso)
        for grupo, casos in grupos.items():
            resultado.append(_parear(nome, grupo, casos, a, b))
    return resultado


def _parear(
    medida: str,
    grupo: str,
    casos: Sequence[str],
    a: Mapping[str, tuple[str, bool]],
    b: Mapping[str, tuple[str, bool]],
) -> Pareada:
    so_antes = tuple(c for c in casos if a[c][1] and not b[c][1])
    so_depois = tuple(c for c in casos if b[c][1] and not a[c][1])
    return Pareada(
        medida=medida,
        grupo=grupo,
        n=len(casos),
        antes=sum(a[c][1] for c in casos) / len(casos),
        depois=sum(b[c][1] for c in casos) / len(casos),
        so_antes=so_antes,
        so_depois=so_depois,
        p=mcnemar(len(so_antes), len(so_depois)),
        intervalo=bootstrap([int(b[c][1]) - int(a[c][1]) for c in casos]),
    )


def _por_caso(rodadas: Sequence[Sequence[dict]], medida: Medida) -> dict[str, tuple[str, bool]]:
    votos: dict[str, list[bool]] = defaultdict(list)
    grupos: dict[str, str] = {}
    for rodada in rodadas:
        for caso in rodada:
            grupos[caso["id"]] = caso["grupo"]
            if caso.get("erro"):
                votos[caso["id"]].append(False)  # uma versão que quebra não acertou
                continue
            try:
                valor = medida(caso)
            except (KeyError, TypeError):
                continue  # a medida é de outro eval
            if valor is not None:
                votos[caso["id"]].append(valor)
    return {i: (grupos[i], sum(v) * 2 > len(v)) for i, v in votos.items() if v}


def mesmo_juiz(caminhos: Sequence[Path]) -> bool:
    """Se todas as rodadas usaram o mesmo modelo de juiz, com as mesmas perguntas."""
    juizes = set()
    for caminho in caminhos:
        contexto = json.loads(Path(caminho).read_text(encoding="utf-8")).get("contexto") or {}
        perguntas = contexto.get("prompts") or {}
        versoes = sorted((n, str(v)) for n, v in perguntas.items() if n.startswith("juiz_"))
        juizes.add((contexto.get("juiz"), tuple(versoes)))
    return len(juizes) == 1


def ler_casos(caminho: Path) -> list[dict]:
    """Os casos de uma rodada gravada com `--saida`."""
    casos = json.loads(Path(caminho).read_text(encoding="utf-8"))["casos"]
    if not isinstance(casos, list) or not casos:
        raise ValueError(f"{caminho} não tem casos")
    return casos


def relatorio(pareadas: Sequence[Pareada]) -> str:
    linhas = [
        "| Medida | Grupo | Casos | Antes | Depois | Só antes | Só depois | p | IC 95% | |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in pareadas:
        baixo, alto = r.intervalo
        linhas.append(
            f"| {r.medida} | {r.grupo} | {r.n} | {r.antes:.1%} | {r.depois:.1%} "
            f"| {len(r.so_antes)} | {len(r.so_depois)} | {r.p:.3f} | {baixo:+.1%} a {alto:+.1%} "
            f"| {'**piorou**' if r.piorou else ''} |"
        )
    pioras = sorted({c for r in pareadas for c in r.so_antes})
    if pioras:
        linhas += ["", f"Casos para ler (só a versão antiga acertou): {', '.join(pioras)}"]
    return "\n".join(linhas)
