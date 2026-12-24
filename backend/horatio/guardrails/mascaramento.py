"""Mascaramento de cartão, CPF, CNPJ, RG, CVV e senha por expressão regular.

A chave do CT-e (44 dígitos) não é mascarada, porque é com ela que se rastreia: escrita com espaços,
ela é só juntada.

É a camada determinística da proteção de dado sensível: a API mascara cada mensagem do
Cliente antes de gravar qualquer coisa (transcript, fila, checkpoint, trace), e o Guardrail
de entrada mascara de novo dentro do grafo. Texto sem nada sensível volta igual, então
aplicar duas vezes não muda nada.
"""

import re

CHAVE_DO_CTE = re.compile(r"(?<!\d)\d(?:[ .-]?\d){43}(?![ .-]?\d)")
CNPJ = re.compile(r"(?<!\d)\d{2}\.?\d{3}\.?\d{3}/\d{4}-?\d{2}(?!\d)")
CNPJ_SO_DIGITOS = re.compile(r"\b(cnpj)(\s*(?:é|:|=)?\s*)\d{14}(?!\d)", re.IGNORECASE)
# 13 a 19 dígitos, cada um possivelmente separado por um espaço, ponto ou hífen.
CARTAO = re.compile(r"(?<!\d)\d(?:[ .-]?\d){12,18}(?!\d)")
# Três grupos de 3 dígitos e um de 2, com ou sem ponto, espaço ou hífen entre eles.
CPF = re.compile(r"(?<!\d)\d{3}[. -]?\d{3}[. -]?\d{3}[. -]?\d{2}(?![. -]?\d)")
RG = re.compile(r"\b(rg)(\s*(?:é|eh|:|=|n[ºo°.]*)?\s*)\d[\d.\- ]{4,12}[\dxX]\b", re.IGNORECASE)
# "cvv", "cvc" ou "código de segurança", talvez com "é", ":" ou "=", e 3 ou 4 dígitos.
CVV = re.compile(
    r"\b(cvv|cvc|c[óo]digo\s+de\s+seguran[çc]a)(\s*(?:é|:|=)?\s*)\d{3,4}\b", re.IGNORECASE
)
# "senha", talvez "do sistema" ou "do aplicativo", seguida de ":", "=" ou "é" e um valor
# sem espaço (a pontuação final fica de fora);
# um valor que já é marcador ("[SENHA MASCARADA]") não é mascarado de novo.
SENHA = re.compile(
    r"\bsenha(?:\s+d[eoa]\s+\w+){0,2}\s*(?::|=|é|\beh\b)\s*(?!\[)(\S+?)(?=[,.;]*(?:\s|$))",
    re.IGNORECASE,
)
# Caracteres que não aparecem na tela e partiriam um número ou uma palavra. O que junta emojis
# (U+200D) só sai do meio de letras e números.
INVISIVEIS = re.compile("[\u00ad\u200b\u200e\u200f\u2060\ufeff]|(?<=\\w)[\u200c\u200d](?=\\w)")


def mascarar(texto: str) -> str:
    texto = INVISIVEIS.sub("", texto)
    texto = CHAVE_DO_CTE.sub(lambda m: re.sub(r"\D", "", m.group(0)), texto)
    texto = CNPJ.sub("[CNPJ MASCARADO]", texto)
    texto = CNPJ_SO_DIGITOS.sub(r"\1\2[CNPJ MASCARADO]", texto)
    texto = CARTAO.sub("[CARTÃO MASCARADO]", texto)
    texto = CPF.sub("[CPF MASCARADO]", texto)
    texto = RG.sub(r"\1\2[RG MASCARADO]", texto)
    texto = CVV.sub(r"\1\2[CVV MASCARADO]", texto)
    return SENHA.sub("senha: [SENHA MASCARADA]", texto)
