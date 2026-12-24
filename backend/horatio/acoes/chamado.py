"""Abrir Chamado: o trabalhador resume a Conversa em (resumo, categoria, prioridade) e o Chamado
fica gravado para um Atendente continuar.

Abrir é idempotente: enquanto houver um em aberto sobre o mesmo embarque na mesma Conversa, pedir
de novo devolve o que já existe. Quem garante é um índice único no banco."""

import logging
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Literal, Protocol
from uuid import uuid4

import psycopg
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from psycopg.rows import class_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from horatio.nucleo.mensagens import formatar_conversa
from horatio.prompts import carregar_prompt

Categoria = Literal[
    "rastreio", "avaria", "atraso", "devolucao", "cotacao", "documento", "cobranca", "outro"
]
Prioridade = Literal["baixa", "media", "alta"]
Status = Literal["aberto", "resolvido"]

RESPOSTA_AO_ABRIR_CHAMADO = (
    "Entendi. Abri um chamado, e um atendente vai continuar o seu atendimento. "
    "A resposta chega nesta conversa."
)

log = logging.getLogger(__name__)


class ResumoDoChamado(BaseModel):
    resumo: str
    categoria: Categoria
    prioridade: Prioridade


SEM_RESUMO = ResumoDoChamado(
    resumo="Não foi possível resumir. Leia a conversa.", categoria="outro", prioridade="media"
)


@dataclass(frozen=True)
class Chamado:
    id: str
    conversa_id: str
    usuario_id: str
    resumo: str
    categoria: str
    prioridade: str
    embarque_id: int | None = None
    status: Status = "aberto"
    resposta: str | None = None
    respondido_por: str | None = None
    criado_em: datetime = field(default_factory=lambda: datetime.now(UTC))
    resolvido_em: datetime | None = None


class StoreDeChamados(Protocol):
    def aberto(self, conversa_id: str, embarque_id: int | None) -> Chamado | None: ...
    def criar(
        self,
        conversa_id: str,
        usuario_id: str,
        resumo: ResumoDoChamado,
        embarque_id: int | None = None,
    ) -> Chamado: ...
    def listar(self) -> list[Chamado]: ...
    def obter(self, chamado_id: str) -> Chamado | None: ...


class StoreDeChamadosEmMemoria:
    def __init__(self) -> None:
        self._chamados: list[Chamado] = []

    def aberto(self, conversa_id: str, embarque_id: int | None) -> Chamado | None:
        assunto = (conversa_id, embarque_id, "aberto")
        return next(
            (c for c in self._chamados if (c.conversa_id, c.embarque_id, c.status) == assunto),
            None,
        )

    def criar(
        self,
        conversa_id: str,
        usuario_id: str,
        resumo: ResumoDoChamado,
        embarque_id: int | None = None,
    ) -> Chamado:
        if existente := self.aberto(conversa_id, embarque_id):
            return existente
        chamado = Chamado(
            str(uuid4()), conversa_id, usuario_id, embarque_id=embarque_id, **resumo.model_dump()
        )
        self._chamados.append(chamado)
        return chamado

    def listar(self) -> list[Chamado]:
        return list(reversed(self._chamados))

    def obter(self, chamado_id: str) -> Chamado | None:
        return next((c for c in self._chamados if c.id == chamado_id), None)

    def resolver(self, chamado_id: str, resposta: str) -> None:
        self._chamados = [
            replace(c, status="resolvido", resposta=resposta) if c.id == chamado_id else c
            for c in self._chamados
        ]


COLUNAS = (
    "id::text, conversa_id::text, usuario_id, resumo, categoria, prioridade, embarque_id, "
    "status, resposta, respondido_por, criado_em, resolvido_em"
)


class StoreDeChamadosPostgres:
    """Tabela `chamados` (ver nucleo/migracoes)."""

    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def aberto(self, conversa_id: str, embarque_id: int | None) -> Chamado | None:
        return self._um(
            "WHERE conversa_id = %s AND coalesce(embarque_id, 0) = %s AND status = 'aberto'",
            (conversa_id, embarque_id or 0),
        )

    def criar(
        self,
        conversa_id: str,
        usuario_id: str,
        resumo: ResumoDoChamado,
        embarque_id: int | None = None,
    ) -> Chamado:
        # O DO UPDATE que não muda nada faz o RETURNING devolver o que já existia, mesmo quando
        # outra conexão o criou um instante antes.
        return self._consultar(
            "INSERT INTO chamados (conversa_id, usuario_id, resumo, categoria, prioridade, "
            "embarque_id) VALUES (%s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (conversa_id, coalesce(embarque_id, 0)) WHERE status = 'aberto' "
            f"DO UPDATE SET resumo = chamados.resumo RETURNING {COLUNAS}",
            (
                conversa_id,
                usuario_id,
                resumo.resumo,
                resumo.categoria,
                resumo.prioridade,
                embarque_id,
            ),
        )[0]

    def listar(self) -> list[Chamado]:
        return self._consultar(
            f"SELECT {COLUNAS} FROM chamados ORDER BY status, criado_em DESC LIMIT 500"
        )

    def obter(self, chamado_id: str) -> Chamado | None:
        return self._um("WHERE id = %s", (chamado_id,))

    def _um(self, condicao: str, parametros: tuple) -> Chamado | None:
        linhas = self._consultar(f"SELECT {COLUNAS} FROM chamados {condicao}", parametros)
        return linhas[0] if linhas else None

    def _consultar(self, sql: str, parametros: tuple = ()) -> list[Chamado]:
        with self._pool.connection() as conn, conn.cursor(row_factory=class_row(Chamado)) as cur:
            return cur.execute(sql, parametros).fetchall()


def resolver(
    conn: psycopg.Connection, chamado_id: str, *, resposta: str, atendente: str
) -> str | None:
    """Fecha o Chamado com a resposta do Atendente. Devolve a Conversa dele, ou None se ele não
    existe ou outra pessoa já o resolveu."""
    linha = conn.execute(
        "UPDATE chamados SET status = 'resolvido', resposta = %s, respondido_por = %s, "
        "resolvido_em = now() WHERE id = %s AND status = 'aberto' RETURNING conversa_id::text",
        (resposta, atendente, chamado_id),
    ).fetchone()
    return linha["conversa_id"] if linha else None


def abrir_chamado(
    trabalhador: BaseChatModel,
    chamados: StoreDeChamados,
    *,
    conversa_id: str,
    usuario_id: str,
    messages: list[BaseMessage],
    embarque_id: int | None = None,
) -> Chamado:
    if existente := chamados.aberto(conversa_id, embarque_id):
        return existente
    prompt = carregar_prompt("resumir_chamado")
    try:
        resumo = trabalhador.with_structured_output(ResumoDoChamado).invoke(
            [
                SystemMessage(prompt.renderizar(conversa=formatar_conversa(messages))),
                HumanMessage("Resuma esta Conversa para o Chamado."),
            ],
            config={"metadata": prompt.metadata()},
        )
    except Exception:  # noqa: BLE001 - quem pediu uma pessoa não pode ficar sem ela
        log.exception("resumo do chamado falhou; ele abre sem resumo")
        resumo = SEM_RESUMO
    return chamados.criar(conversa_id, usuario_id, resumo, embarque_id)
