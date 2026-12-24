"""Rotas do Atendente, só para operadores do Ariel: Chamados, a resposta a cada um e a Memória
Procedural de cada usuário."""

from typing import Annotated, Protocol

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints

from horatio.acoes.chamado import Chamado, StoreDeChamadosPostgres, resolver
from horatio.api.dependencias import Conexao, Operador, Pool, exigir_operador, uuid_ou_404
from horatio.conversas.conversas import Mensagem, listar_mensagens
from horatio.fila.fila import enfileirar_resposta_do_chamado
from horatio.memoria.procedural import MAXIMO_DE_PREFERENCIAS, TAMANHO_DA_PREFERENCIA


class MemoriaProcedural(Protocol):
    """O que a API precisa da Memória Procedural: as instruções do Atendente e as preferências
    pedidas pelo Cliente. A implementação real está em `horatio.memoria.procedural`, sobre o
    Store do LangGraph; os testes usam um dicionário."""

    def ler(self, usuario_id: str) -> str: ...
    def escrever(self, usuario_id: str, texto: str) -> None: ...
    def ler_preferencias(self, usuario_id: str) -> list[str]: ...
    def escrever_preferencias(self, usuario_id: str, itens: list[str]) -> None: ...


Preferencia = Annotated[str, Field(max_length=TAMANHO_DA_PREFERENCIA)]


class EdicaoProcedural(BaseModel):
    """Sem `preferencias`, a lista fica como está; com ela, a lista é substituída, e é assim
    que o Atendente apaga uma preferência ou todas."""

    texto: str = Field(max_length=4000)
    preferencias: list[Preferencia] | None = Field(default=None, max_length=MAXIMO_DE_PREFERENCIAS)


class MemoriaProceduralDoCliente(BaseModel):
    texto: str
    preferencias: list[str]


class RespostaDoAtendente(BaseModel):
    """O texto aparece para o Cliente, como foi escrito."""

    resposta: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=5, max_length=2000)
    ]


class UsuarioDaLista(BaseModel):
    id: str


class ConversaDoChamado(BaseModel):
    chamado: Chamado
    mensagens: list[Mensagem]


router = APIRouter(prefix="/atendente", dependencies=[Depends(exigir_operador)])


def _memoria(request: Request) -> MemoriaProcedural:
    memoria = request.app.state.memoria_procedural
    if memoria is None:
        raise HTTPException(status_code=503, detail="Memória Procedural não configurada")
    return memoria


@router.get("/chamados")
def chamados(pool: Pool) -> list[Chamado]:
    return StoreDeChamadosPostgres(pool).listar()


@router.get("/chamados/{chamado_id}/conversa")
def conversa_do_chamado(pool: Pool, conn: Conexao, chamado_id: str) -> ConversaDoChamado:
    chamado = StoreDeChamadosPostgres(pool).obter(uuid_ou_404(chamado_id))
    if chamado is None:
        raise HTTPException(status_code=404, detail="Chamado não encontrado")
    return ConversaDoChamado(chamado=chamado, mensagens=listar_mensagens(conn, chamado.conversa_id))


@router.post("/chamados/{chamado_id}/resposta", status_code=204)
def responder_chamado(
    conn: Conexao, operador: Operador, chamado_id: str, corpo: RespostaDoAtendente
) -> None:
    """Resolve o Chamado e leva a resposta à Conversa, na mesma transação."""
    chamado_id = uuid_ou_404(chamado_id)
    with conn.transaction():
        conversa_id = resolver(conn, chamado_id, resposta=corpo.resposta, atendente=operador.email)
        if conversa_id is None:
            raise HTTPException(
                status_code=409, detail="Este chamado não existe ou já foi resolvido."
            )
        enfileirar_resposta_do_chamado(conn, conversa_id, chamado_id)


def _ler(memoria: MemoriaProcedural, usuario_id: str) -> MemoriaProceduralDoCliente:
    return MemoriaProceduralDoCliente(
        texto=memoria.ler(usuario_id), preferencias=memoria.ler_preferencias(usuario_id)
    )


@router.get("/usuarios")
def usuarios(conn: Conexao) -> list[UsuarioDaLista]:
    """Quem já conversou, para o Atendente escolher de quem é a memória."""
    linhas = conn.execute(
        "SELECT usuario_id AS id FROM conversas GROUP BY usuario_id "
        "ORDER BY max(atualizada_em) DESC LIMIT 200"
    ).fetchall()
    return [UsuarioDaLista(**linha) for linha in linhas]


@router.get("/usuarios/{usuario_id}/memoria-procedural")
def ler_memoria(request: Request, usuario_id: str) -> MemoriaProceduralDoCliente:
    return _ler(_memoria(request), usuario_id)


@router.put("/usuarios/{usuario_id}/memoria-procedural")
def escrever_memoria(
    request: Request, usuario_id: str, corpo: EdicaoProcedural
) -> MemoriaProceduralDoCliente:
    memoria = _memoria(request)
    memoria.escrever(usuario_id, corpo.texto)
    if corpo.preferencias is not None:
        memoria.escrever_preferencias(usuario_id, corpo.preferencias)
    return _ler(memoria, usuario_id)
