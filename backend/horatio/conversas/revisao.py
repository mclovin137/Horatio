"""A fila de revisão: respostas reais que deram sinal de problema, para uma pessoa julgar e
transformar em caso de eval.

A fila só aponta para o transcript, que já está mascarado; nada é copiado até alguém revisar. O
texto revisado é outra coisa: a tela sugere sem e-mail e telefone,
a pessoa confere e corrige, e ele é apagado depois do prazo.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

import psycopg
from psycopg.rows import class_row

from horatio.guardrails.mascaramento import mascarar

Veredito = Literal["aprovada", "reprovada", "descartada"]
MAXIMO_NA_FILA = 100
MENSAGENS_ANTERIORES = 6

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
TELEFONE = re.compile(r"(?<!\d)(?:\+?55 ?)?\(?\d{2}\)?[ -]?9?\d{4}[ -]?\d{4}(?!\d)")

_NA_FILA = """
    FROM sinais_do_turno s
    JOIN mensagens m ON m.id = s.mensagem_id
    JOIN mensagens p ON p.message_id = s.turno
    LEFT JOIN respostas_reprovadas x ON x.mensagem_id = s.mensagem_id
    LEFT JOIN revisoes_de_eval r ON r.mensagem_id = s.mensagem_id
    LEFT JOIN detalhes_do_turno d ON d.mensagem_id = s.mensagem_id
    WHERE r.mensagem_id IS NULL AND s.criado_em > now() - make_interval(days => %(dias)s)
"""
_COM_PROBLEMA = "AND (s.ajudou IS FALSE OR s.reprovacoes > 0 OR s.trechos = 0)"


@dataclass(frozen=True)
class ParaRevisar:
    mensagem_id: str
    conversa_id: str
    pergunta: str
    resposta: str
    ajudou: bool | None
    reprovacoes: int
    motivo_da_reprovacao: str | None
    escalada_por: str | None
    bloqueio: str | None
    trechos: int | None
    documentos: list[str] | None
    criado_em: datetime
    reprovada: str | None
    """O que o chatbot escreveu e o Cliente não recebeu."""
    duracao_ms: int
    primeiro_token_ms: int | None
    tokens_entrada: int | None
    tokens_saida: int | None
    versoes: dict[str, str]
    trechos_usados: list[dict[str, Any]]
    chamadas: list[dict[str, Any]]


@dataclass(frozen=True)
class CasoRevisado:
    mensagem_id: str
    veredito: Veredito
    pergunta: str
    resposta: str
    critica: str
    documento: str | None
    resposta_certa: str | None


def fila(conn: psycopg.Connection, dias: int, *, todas: bool = False) -> list[ParaRevisar]:
    """Primeiro o que o Cliente disse que não ajudou, depois o mais recente. Com `todas`, entram
    também as que não deram sinal de problema: sem as boas, o conjunto de avaliação fica torto."""
    return _buscar(
        conn,
        f"{'' if todas else _COM_PROBLEMA} "
        "ORDER BY (s.ajudou IS FALSE) DESC, s.criado_em DESC LIMIT %(n)s",
        dias,
        n=MAXIMO_NA_FILA,
    )


def tamanho_da_fila(conn: psycopg.Connection, dias: int) -> int:
    return conn.execute(
        f"SELECT count(*) AS n {_NA_FILA} {_COM_PROBLEMA}", {"dias": dias}
    ).fetchone()["n"]


def obter(conn: psycopg.Connection, mensagem_id: str, dias: int) -> ParaRevisar | None:
    linhas = _buscar(conn, "AND s.mensagem_id = %(id)s", dias, id=mensagem_id)
    return linhas[0] if linhas else None


def _buscar(conn: psycopg.Connection, fim: str, dias: int, **outros: Any) -> list[ParaRevisar]:
    with conn.cursor(row_factory=class_row(ParaRevisar)) as cur:
        return cur.execute(
            "SELECT s.mensagem_id::text, m.conversa_id::text, p.conteudo AS pergunta, "
            "m.conteudo AS resposta, s.ajudou, s.reprovacoes, s.motivo_da_reprovacao, "
            "s.escalada_por, s.bloqueio, s.trechos, s.documentos, s.criado_em, "
            "x.resposta AS reprovada, s.duracao_ms, s.primeiro_token_ms, s.tokens_entrada, "
            "s.tokens_saida, s.versoes, coalesce(d.trechos, '[]') AS trechos_usados, "
            "coalesce(d.chamadas, '[]') AS chamadas "
            f"{_NA_FILA} {fim}",
            {"dias": dias, **outros},
        ).fetchall()


def esconder(texto: str) -> str:
    """O texto sem e-mail, telefone nem documento. É uma ajuda, não uma garantia: nomes continuam,
    e quem revisa confere."""
    return TELEFONE.sub("[TELEFONE]", EMAIL.sub("[E-MAIL]", mascarar(texto)))


def revisar(
    conn: psycopg.Connection,
    mensagem_id: str,
    veredito: Veredito,
    *,
    dias: int,
    pergunta: str = "",
    resposta: str = "",
    critica: str = "",
    documento: str | None = None,
    resposta_certa: str | None = None,
) -> bool:
    """Grava o julgamento; False se outra pessoa já revisou. O descarte não guarda texto."""
    textos: tuple[str | None, ...] = (None,) * 5
    if veredito != "descartada":
        certa = mascarar(resposta_certa) if resposta_certa else None
        textos = (mascarar(pergunta), mascarar(resposta), mascarar(critica), documento, certa)
    cursor = conn.execute(
        "INSERT INTO revisoes_de_eval (mensagem_id, veredito, pergunta, resposta, critica, "
        "documento, resposta_certa, apaga_em) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, now() + make_interval(days => %s)) "
        "ON CONFLICT (mensagem_id) DO NOTHING",
        (mensagem_id, veredito, *textos, dias),
    )
    return cursor.rowcount == 1


def guardar_reprovada(conn: psycopg.Connection, mensagem_id: str, resposta: str) -> None:
    conn.execute(
        "INSERT INTO respostas_reprovadas (mensagem_id, resposta) VALUES (%s, %s)",
        (mensagem_id, mascarar(resposta)),
    )


def apagar_reprovadas(conn: psycopg.Connection, dias: int) -> int:
    """As que já saíram da fila, e os detalhes do turno: sem ninguém para julgar, o texto não tem
    por que ficar."""
    apagadas = 0
    for tabela in ("respostas_reprovadas", "detalhes_do_turno"):
        apagadas += conn.execute(
            f"DELETE FROM {tabela} t USING sinais_do_turno s WHERE s.mensagem_id = t.mensagem_id "
            "AND (s.criado_em <= now() - make_interval(days => %s) "
            "OR EXISTS (SELECT 1 FROM revisoes_de_eval v WHERE v.mensagem_id = t.mensagem_id))",
            (dias,),
        ).rowcount
    return apagadas


def apagar_vencidas(conn: psycopg.Connection) -> int:
    return conn.execute("DELETE FROM revisoes_de_eval WHERE apaga_em <= now()").rowcount


def casos_revisados(conn: psycopg.Connection) -> list[CasoRevisado]:
    with conn.cursor(row_factory=class_row(CasoRevisado)) as cur:
        return cur.execute(
            "SELECT mensagem_id::text, veredito, pergunta, resposta, critica, documento, "
            "resposta_certa FROM revisoes_de_eval "
            "WHERE veredito <> 'descartada' AND apaga_em > now() ORDER BY revisada_em"
        ).fetchall()
