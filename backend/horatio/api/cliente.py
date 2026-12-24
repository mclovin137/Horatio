"""Rotas do chat, protegidas pela sessão de login: Conversas, mensagens (202 idempotente) e os
últimos embarques do usuário.

Toda mensagem é mascarada aqui, na borda, antes de qualquer gravação: cartão, CPF, CNPJ, CVV e
senha nunca chegam ao transcript, à fila, ao checkpoint nem ao trace.
"""

from datetime import date

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from horatio.api.dependencias import (
    Conexao,
    SessaoAtual,
    UsuarioId,
    exigir_sessao,
    uuid_ou_404,
)
from horatio.ariel.tipos import AbrirAriel, ArielForaDoAr, ArielRecusou, SessaoDoArielVencida
from horatio.conversas.conversas import (
    Conversa,
    Mensagem,
    criar_conversa,
    listar_conversas,
    listar_mensagens,
    obter_conversa,
)
from horatio.conversas.sinais import dar_nota
from horatio.fila.fila import FilaCheia, enfileirar_mensagem
from horatio.guardrails.mascaramento import mascarar

router = APIRouter(dependencies=[Depends(exigir_sessao)])


class NovaConversa(BaseModel):
    titulo: str | None = Field(default=None, max_length=200)


class NovaMensagem(BaseModel):
    message_id: str = Field(min_length=1, max_length=100)
    conteudo: str = Field(min_length=1, max_length=4000)


class MensagemRecebida(BaseModel):
    enfileirada: bool
    conteudo: str


class Nota(BaseModel):
    """`null` retira a nota."""

    ajudou: bool | None


class EmbarqueNaTela(BaseModel):
    id: int
    chave_cte: str
    previsao: date | None
    estado: str
    atraso: bool
    avaria: bool


def conversa_do_cliente(conn: psycopg.Connection, conversa_id: str, usuario_id: str) -> Conversa:
    """A Conversa, se for deste Cliente; 404 caso contrário (sem revelar que ela existe)."""
    conversa = obter_conversa(conn, uuid_ou_404(conversa_id))
    if conversa is None or conversa.usuario_id != usuario_id:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    return conversa


@router.post("/conversas", status_code=201)
def criar(conn: Conexao, usuario_id: UsuarioId, corpo: NovaConversa | None = None) -> dict:
    titulo = mascarar(corpo.titulo) if corpo and corpo.titulo else None
    return {"id": criar_conversa(conn, usuario_id, titulo)}


@router.get("/conversas")
def listar(conn: Conexao, usuario_id: UsuarioId) -> list[Conversa]:
    return listar_conversas(conn, usuario_id)


@router.get("/conversas/{conversa_id}")
def detalhe(conn: Conexao, usuario_id: UsuarioId, conversa_id: str) -> Conversa:
    return conversa_do_cliente(conn, conversa_id, usuario_id)


@router.post("/conversas/{conversa_id}/mensagens", status_code=202)
def enviar(
    conn: Conexao, sessao: SessaoAtual, conversa_id: str, corpo: NovaMensagem
) -> MensagemRecebida:
    conversa = conversa_do_cliente(conn, conversa_id, sessao.email)
    conteudo = mascarar(corpo.conteudo.strip())
    try:
        enfileirada = enfileirar_mensagem(conn, conversa.id, corpo.message_id, conteudo, sessao)
    except FilaCheia:
        raise HTTPException(
            status_code=429,
            detail="Você já tem várias perguntas esperando. Aguarde as respostas.",
            headers={"Retry-After": "10"},
        ) from None
    return MensagemRecebida(enfileirada=enfileirada, conteudo=conteudo)


@router.get("/conversas/{conversa_id}/mensagens")
def mensagens(conn: Conexao, usuario_id: UsuarioId, conversa_id: str) -> list[Mensagem]:
    conversa = conversa_do_cliente(conn, conversa_id, usuario_id)
    return listar_mensagens(conn, conversa.id)


@router.put("/conversas/{conversa_id}/mensagens/{mensagem_id}/nota", status_code=204)
def dar_nota_a_resposta(
    conn: Conexao, usuario_id: UsuarioId, conversa_id: str, mensagem_id: str, corpo: Nota
) -> None:
    conversa = conversa_do_cliente(conn, conversa_id, usuario_id)
    if not dar_nota(conn, conversa.id, uuid_ou_404(mensagem_id), corpo.ajudou):
        raise HTTPException(status_code=404, detail="Esta resposta não recebe nota.")


@router.get("/embarques")
def embarques(request: Request, sessao: SessaoAtual) -> list[EmbarqueNaTela]:
    """Os últimos embarques de quem está na sessão, para o painel ao lado do chat."""
    abrir: AbrirAriel = request.app.state.abrir_ariel
    try:
        ariel = abrir(sessao.id)
        rastreios = [ariel.rastrear(e) for e in ariel.embarques()]
    except SessaoDoArielVencida as exc:
        raise HTTPException(
            status_code=409, detail="O acesso ao Ariel venceu. Entre de novo."
        ) from exc
    except (ArielForaDoAr, ArielRecusou) as exc:
        raise HTTPException(status_code=502, detail="O Ariel não respondeu agora.") from exc
    return [
        EmbarqueNaTela(
            id=r.embarque.id,
            chave_cte=r.embarque.chave_cte,
            previsao=r.embarque.previsao,
            estado=r.estado,
            atraso=r.atraso,
            avaria=r.avaria,
        )
        for r in rastreios
    ]
