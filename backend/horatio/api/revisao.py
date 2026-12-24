"""Rotas da revisão, protegidas pela sessão de login: os números do chatbot em uso, a fila de
respostas com sinal de problema e o julgamento de cada uma."""

from datetime import datetime
from functools import cache
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints, model_validator

from horatio.api.dependencias import Conexao, Configuracao, exigir_operador, uuid_ou_404
from horatio.conversas import revisao, sinais
from horatio.conversas.conversas import Mensagem, listar_mensagens
from horatio.conversas.revisao import ParaRevisar, Veredito
from horatio.rag.documentos import carregar_documentos
from horatio.rag.ingestao import PASTA_PADRAO

router = APIRouter(prefix="/atendente", dependencies=[Depends(exigir_operador)])

Texto = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]


class ItemDaFila(BaseModel):
    mensagem_id: str
    pergunta: str
    nota_ruim: bool
    reprovacoes: int
    motivo_da_reprovacao: str | None
    segurada: bool
    barrada: str | None
    sem_trecho: bool
    criado_em: datetime


class Medidas(BaseModel):
    duracao_ms: int
    primeiro_token_ms: int | None
    tokens_entrada: int | None
    tokens_saida: int | None
    versoes: dict[str, str]


class TrechoUsado(BaseModel):
    documento: str
    indice: int
    texto: str
    nota: float | None


class ChamadaDeAcao(BaseModel):
    nome: str
    args: dict[str, Any]
    resultado: str


class DetalheDaRevisao(BaseModel):
    item: ItemDaFila
    conversa: list[Mensagem]
    documentos: list[str]
    trechos: list[TrechoUsado]
    chamadas: list[ChamadaDeAcao]
    medidas: Medidas
    reprovada: str | None
    pergunta_sugerida: str
    resposta_sugerida: str


class DocumentoDaBase(BaseModel):
    nome: str
    titulo: str


class Julgamento(BaseModel):
    veredito: Veredito
    pergunta: Texto = ""
    resposta: Texto = ""
    critica: Texto = ""
    documento: str | None = Field(default=None, max_length=200)
    resposta_certa: Texto | None = None
    sem_dado_pessoal: bool = False

    @model_validator(mode="after")
    def _completo(self) -> "Julgamento":
        if self.veredito == "descartada":
            return self
        if not (self.pergunta and self.resposta and self.critica):
            raise ValueError("pergunta, resposta e motivo são obrigatórios")
        if not self.sem_dado_pessoal:
            raise ValueError("confirme que o texto não identifica ninguém")
        if bool(self.documento) != bool(self.resposta_certa):
            raise ValueError("o documento certo e a resposta certa vão juntos")
        return self


@cache
def _documentos_do_cliente() -> list[DocumentoDaBase]:
    return [
        DocumentoDaBase(nome=d.nome, titulo=d.titulo)
        for d in carregar_documentos(PASTA_PADRAO)
        if d.publico == "cliente"
    ]


def _item(r: ParaRevisar) -> ItemDaFila:
    return ItemDaFila(
        mensagem_id=r.mensagem_id,
        pergunta=r.pergunta,
        nota_ruim=r.ajudou is False,
        reprovacoes=r.reprovacoes,
        motivo_da_reprovacao=r.motivo_da_reprovacao,
        segurada=r.escalada_por == "guardrail_saida",
        barrada=r.bloqueio,
        sem_trecho=r.trechos == 0,
        criado_em=r.criado_em,
    )


@router.get("/qualidade")
def qualidade(conn: Conexao, config: Configuracao) -> dict[str, Any]:
    dias = config.revisao_dias
    return {
        "dias": dias,
        "coletando": config.coleta_de_evals,
        "para_revisar": revisao.tamanho_da_fila(conn, dias),
        **sinais.numeros(conn, dias),
    }


@router.get("/documentos")
def documentos() -> list[DocumentoDaBase]:
    """Os documentos que o Cliente enxerga, para apontar qual respondia à pergunta."""
    return _documentos_do_cliente()


@router.get("/revisoes")
def fila(conn: Conexao, config: Configuracao, todas: bool = False) -> list[ItemDaFila]:
    return [_item(r) for r in revisao.fila(conn, config.revisao_dias, todas=todas)]


@router.get("/revisoes/{mensagem_id}")
def detalhe(conn: Conexao, config: Configuracao, mensagem_id: str) -> DetalheDaRevisao:
    r = _na_fila(conn, config, mensagem_id)
    ate_a_resposta: list[Mensagem] = []
    for mensagem in listar_mensagens(conn, r.conversa_id):
        ate_a_resposta.append(mensagem)
        if mensagem.id == r.mensagem_id:
            break
    # O caso de teste é sobre o que o chatbot escreveu, e não sobre o texto fixo que saiu.
    pergunta = revisao.esconder(r.pergunta)
    resposta = revisao.esconder(r.reprovada or r.resposta)
    return DetalheDaRevisao(
        item=_item(r),
        conversa=ate_a_resposta[-(revisao.MENSAGENS_ANTERIORES + 2) :],
        documentos=r.documentos or [],
        trechos=[TrechoUsado(**t) for t in r.trechos_usados],
        chamadas=[ChamadaDeAcao(**c) for c in r.chamadas],
        medidas=Medidas(**{campo: getattr(r, campo) for campo in Medidas.model_fields}),
        reprovada=r.reprovada,
        pergunta_sugerida=pergunta,
        resposta_sugerida=resposta,
    )


@router.post("/revisoes/{mensagem_id}", status_code=204)
def julgar(conn: Conexao, config: Configuracao, mensagem_id: str, corpo: Julgamento) -> None:
    r = _na_fila(conn, config, mensagem_id)
    if corpo.documento and corpo.documento not in {d.nome for d in _documentos_do_cliente()}:
        raise HTTPException(status_code=422, detail="Documento não encontrado na base.")
    gravada = revisao.revisar(
        conn,
        r.mensagem_id,
        corpo.veredito,
        dias=config.revisao_dias,
        **corpo.model_dump(exclude={"veredito", "sem_dado_pessoal"}),
    )
    if not gravada:
        raise HTTPException(status_code=409, detail="Outra pessoa já revisou esta resposta.")


def _na_fila(conn: Conexao, config: Configuracao, mensagem_id: str) -> ParaRevisar:
    r = revisao.obter(conn, uuid_ou_404(mensagem_id), config.revisao_dias)
    if r is None:
        raise HTTPException(status_code=404, detail="Esta resposta não está mais na fila.")
    return r
