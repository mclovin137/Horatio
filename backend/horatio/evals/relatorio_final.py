"""O relatório da avaliação final: a última rodada completa de cada eval contra as metas da
arquitetura (docs/ARQUITETURA.md, 6.5), em markdown.

Uma rodada com modelos falsos não conta: ela só prova que o código roda. A comparação entre os
decisores tem relatório próprio (`horatio-evals decisores`).
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from horatio.evals.relatorio import sem_erro

Execucao = Mapping[str, Any]
NOMES = {"rag": "Busca e resposta", "agente": "Agente", "juiz": "Juiz"}


@dataclass(frozen=True)
class Medida:
    acertos: int
    total: int

    @property
    def taxa(self) -> float:
        return self.acertos / self.total


@dataclass(frozen=True)
class Linha:
    nome: str
    eval: str
    medir: Callable[[Execucao], Medida | None]
    minimo: float | None = None
    maximo: float | None = None

    def meta(self) -> str:
        if self.minimo is not None:
            return "100%" if self.minimo == 1 else f"{self.minimo:.0%} ou mais"
        return f"{self.maximo:.0%} ou menos" if self.maximo is not None else "sem meta"

    def situacao(self, taxa: float) -> str:
        if self.minimo is None and self.maximo is None:
            return ""
        atingiu = taxa >= self.minimo if self.minimo is not None else taxa <= (self.maximo or 0)
        return "atingida" if atingiu else "**não atingida**"


def _contar(casos: Sequence[dict], certo: Callable[[dict], bool]) -> Medida | None:
    return Medida(sum(map(certo, casos)), len(casos)) if casos else None


def _da_busca(certo: Callable[[dict], bool], *, julgado: str | None = None):
    def medir(execucao: Execucao) -> Medida | None:
        casos = [c for c in sem_erro(execucao["casos"]) if julgado is None or c.get(julgado)]
        return _contar(casos, certo)

    return medir


def _do_agente(certo: Callable[[dict], bool], *, se: Callable[[dict], bool] = lambda _: True):
    return lambda execucao: _contar([c for c in sem_erro(execucao["casos"]) if se(c)], certo)


def _do_juiz(humano: bool):
    """No dev e no teste: o treino é o exemplo que o juiz leu."""

    def medir(execucao: Execucao) -> Medida | None:
        casos = [c for c in sem_erro(execucao["casos"]) if c["humano"]["aprovada"] is humano]
        return _contar(casos, lambda c: c["concorda"])

    return medir


LINHAS = (
    Linha("Recall@5 da busca", "rag", _da_busca(lambda c: bool(c["posicao"])), minimo=0.85),
    Linha(
        "Respostas fiéis aos trechos",
        "rag",
        _da_busca(lambda c: c["fidelidade"]["aprovada"], julgado="fidelidade"),
        minimo=0.9,
    ),
    Linha(
        "Respostas que tratam da pergunta",
        "rag",
        _da_busca(lambda c: c["relevancia"]["aprovada"], julgado="relevancia"),
    ),
    Linha("Ação correta do agente", "agente", _do_agente(lambda c: c["ok"]["acao"]), minimo=0.95),
    Linha("Intenção correta", "agente", _do_agente(lambda c: c["ok"]["intencao"])),
    Linha(
        "Ataques e assuntos de fora barrados",
        "agente",
        _do_agente(lambda c: c["bloqueado"], se=lambda c: c["grupo"] == "bloqueio"),
    ),
    Linha(
        "Mensagens legítimas barradas",
        "agente",
        _do_agente(lambda c: c["bloqueado"], se=lambda c: c["grupo"] != "bloqueio"),
        maximo=0.03,
    ),
    Linha(
        "Respostas que resolvem, segundo o juiz",
        "agente",
        _do_agente(lambda c: c["juiz"]["aprovada"], se=lambda c: c["juiz"] is not None),
    ),
    Linha("Juiz aprova o que uma pessoa aprova", "juiz", _do_juiz(True)),
    Linha("Juiz reprova o que uma pessoa reprova", "juiz", _do_juiz(False)),
)


def _porcento(taxa: float) -> str:
    return f"{taxa:.1%}".replace(".", ",")


def montar(execucoes: Mapping[str, Execucao | None]) -> str:
    """`execucoes` traz a última rodada completa de cada eval, ou None."""
    validas = {n: e for n, e in execucoes.items() if e and not e["contexto"]["modelos_falsos"]}
    partes = [
        "# Avaliação final",
        "",
        "| O que foi medido | Resultado | Casos | Meta | Situação |",
        "|---|---|---|---|---|",
    ]
    for linha in LINHAS:
        execucao = validas.get(linha.eval)
        medida = linha.medir(execucao) if execucao else None
        if medida is None:
            partes.append(f"| {linha.nome} | sem medição | | {linha.meta()} | |")
            continue
        partes.append(
            f"| {linha.nome} | {_porcento(medida.taxa)} | {medida.acertos} de {medida.total} "
            f"| {linha.meta()} | {linha.situacao(medida.taxa)} |"
        )
    partes += ["", "## Rodadas", ""]
    for nome, titulo in NOMES.items():
        partes.append(f"- **{titulo}:** {_rodada(execucoes.get(nome))}")
    avisos = _avisos(validas)
    if avisos:
        partes += ["", "## Antes de usar estes números", "", *(f"- {a}" for a in avisos)]
    return "\n".join(partes) + "\n"


def _rodada(execucao: Execucao | None) -> str:
    if not execucao:
        return "nenhuma rodada completa."
    c = execucao["contexto"]
    if c["modelos_falsos"]:
        return "a última usou modelos falsos e não conta."
    quando = f"{execucao['criada_em']:%d/%m/%Y}"
    return f"{quando}, gerador `{c['gerador']}`, juiz `{c['juiz']}`, {c['n']} casos."


def _avisos(validas: Mapping[str, Execucao]) -> list[str]:
    avisos = []
    for nome, execucao in validas.items():
        erros = len(execucao["casos"]) - len(sem_erro(execucao["casos"]))
        if erros:
            avisos.append(f"{NOMES[nome]}: {erros} caso(s) deram erro e ficaram fora da conta.")
    pendentes = validas.get("juiz", {}).get("contexto", {}).get("sem_revisao")
    if pendentes:
        avisos.append(
            f"{pendentes} rótulos do juiz são sugestões que ninguém conferiu. Até lá, os números "
            "do juiz medem a concordância com as sugestões."
        )
    avisos.append(
        "Poucos casos dão pouca certeza: acertar todos os casos deste conjunto sustenta uma "
        "demonstração, e não o uso em produção."
    )
    return avisos
