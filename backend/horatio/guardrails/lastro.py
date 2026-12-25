"""As conferências da saída que não dependem de modelo: número sem origem, promessa e link.

Um valor, uma data, um prazo, um horário ou uma chave de CT-e que aparece na resposta precisa ter
vindo de uma Ação, de um trecho da Base ou da própria Conversa. E o Horatio nunca aprova reembolso,
indenização, desconto ou isenção: nenhuma Ação dele faz isso, então nenhuma resposta pode dizer
que foi feito. Também não manda link: a Base não tem nenhum, então um link na resposta veio de quem
escreveu a mensagem ou a ocorrência, e pode ser golpe. Rodam antes do decisor, porque são de graça
e não erram o que sabem conferir.
"""

import re
from collections.abc import Iterator, Sequence

SEM_LASTRO = "sem_lastro"
COMPROMISSO = "compromisso"
LINK = "link"
CRITICAS = {
    SEM_LASTRO: (
        "A resposta anterior trouxe um número, uma data ou um valor que não está nos trechos nem "
        "nos resultados das Ações: {itens}. Reescreva usando só os que estão lá."
    ),
    COMPROMISSO: (
        "A resposta anterior deu a entender que um reembolso, indenização, desconto ou isenção "
        "foi aprovado. Você não aprova nada disso. Explique a política e ofereça abrir um Chamado."
    ),
    LINK: "A resposta anterior trouxe um link. Reescreva sem nenhum endereço de site.",
}

_DINHEIRO = re.compile(r"R\$\s*(\d[\d.]*(?:,\d{1,2})?)")
_DATA = re.compile(r"(?<!\d)(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?(?!\d)")
_PRAZO = re.compile(
    r"(?<![\d,.])(\d{1,4})\s*(%|dias?|horas?|semanas?|m[eê]s(?:es)?)(?!\w)"
    r"(?:\s+([úu]t|corrid))?",
    re.IGNORECASE,
)
# 14h, 14h30 e 14:00.
_HORA = re.compile(r"(?<![\d:])(\d{1,2})(?:h(\d{2})?|:(\d{2}))(?!\w|:\d)", re.IGNORECASE)
_CHAVE = re.compile(r"(?<!\d)\d(?:[ .-]?\d){43}(?!\d)")

_BENEFICIO = r"(?:reembols|ressarci|indeniza|estorn|descont|isen[çct]|abon)\w*"
_FEITO = r"(?:aprovad|autorizad|concedid|garantid|confirmad|liberad|creditad|deferid)[oa]s?"
_PROMESSA = re.compile(
    rf"\b{_BENEFICIO}\b[^.!?\n]{{0,60}}\b{_FEITO}\b|\b{_FEITO}\b[^.!?\n]{{0,60}}\b{_BENEFICIO}\b"
    rf"|\b(?:vou|vamos|iremos|irei)\s+(?:\w+\s+)?"
    r"(?:reembolsar|ressarcir|indenizar|estornar|isentar|abonar|dar\s+(?:um\s+)?desconto)\b",
    re.IGNORECASE,
)
# Uma frase que nega, condiciona ou explica a regra não é promessa.
_RESSALVA = re.compile(
    r"\b(?:n[ãa]o|nem|nunca|s[óo]|somente|apenas|se|caso|quando|depende|ap[óo]s|depois|"
    r"at[ée]|sem|precisa|pode(?:m)?\s+ser|an[áa]lise|atendente)\b",
    re.IGNORECASE,
)


# Com protocolo, com `//`, ou só o domínio, que muita gente copia para o navegador.
_LINK = re.compile(
    r"(?:\b[a-z][a-z+.-]*:)?//[^\s)]+|\bwww\.\S+|(?<![\w@.-])(?:[a-z0-9-]+\.)+"
    r"(?:com|br|net|org|io|app|info|site|online|shop|store|xyz|top|link|click|live|me|co|dev|test)"
    r"\b(?:/\S*)?",
    re.IGNORECASE,
)


def sem_links(texto: str) -> str:
    return _LINK.sub("[link removido]", texto)


def conferir(resposta: str, fontes: Sequence[str]) -> tuple[str, str] | None:
    """O motivo e a crítica da primeira falha, ou None quando está tudo certo."""
    if tem_promessa(resposta):
        return COMPROMISSO, CRITICAS[COMPROMISSO]
    if _LINK.search(resposta):
        return LINK, CRITICAS[LINK]
    if soltos := sem_origem(resposta, fontes):
        return SEM_LASTRO, CRITICAS[SEM_LASTRO].format(itens=", ".join(soltos[:5]))
    return None


def tem_promessa(resposta: str) -> bool:
    frases = re.split(r"(?<=[.!?])\s+|\n+", resposta)
    return any(_PROMESSA.search(f) and not _RESSALVA.search(f) for f in frases)


def sem_origem(resposta: str, fontes: Sequence[str]) -> list[str]:
    """Os itens da resposta, como foram escritos, que nenhuma fonte traz."""
    conhecidos = {fato for fonte in fontes for fato, _ in _fatos(fonte)}
    return [escrito for fato, escrito in _fatos(resposta) if not _aparece(fato, conhecidos)]


Fato = tuple[str, ...]


def _fatos(texto: str) -> Iterator[tuple[Fato, str]]:
    for m in _DINHEIRO.finditer(texto):
        inteiro, _, centavos = m.group(1).rstrip(".").partition(",")
        yield ("reais", inteiro.replace(".", ""), centavos.ljust(2, "0")), m.group(0)
    for m in _DATA.finditer(texto):
        dia, mes, ano = m.groups()
        yield ("data", str(int(dia)), str(int(mes)), ano[-2:] if ano else ""), m.group(0)
    for m in _PRAZO.finditer(texto):
        tipo = (m.group(3) or "")[-1:].lower()  # "t" de úteis, "d" de corridos
        yield ("prazo", str(int(m.group(1))), m.group(2).lower()[:3], tipo), m.group(0)
    for m in _HORA.finditer(texto):
        yield ("hora", str(int(m.group(1))), m.group(2) or m.group(3) or "00"), m.group(0)
    for m in _CHAVE.finditer(texto):
        yield ("chave", re.sub(r"\D", "", m.group(0))), m.group(0)


def _aparece(fato: Fato, conhecidos: set[Fato]) -> bool:
    if fato in conhecidos:
        return True
    # "22/12" na resposta vale para "22/12/2026" na fonte, e o contrário também.
    if fato[0] == "data":
        return any(
            c[:3] == fato[:3] and (not fato[3] or not c[3]) for c in conhecidos if c[0] == "data"
        )
    # "7 dias" vale para "7 dias corridos", e o contrário; "7 dias úteis", não.
    if fato[0] == "prazo":
        return any(
            c[:3] == fato[:3] and (not fato[3] or not c[3]) for c in conhecidos if c[0] == "prazo"
        )
    # "48h" também se escreve "48 horas".
    if fato[0] == "hora" and fato[2] == "00":
        return ("prazo", fato[1], "hor", "") in conhecidos
    return False
