"""Stream SSE de uma Conversa, protegido pela sessão de login: LISTEN no canal da Conversa e
repasse de cada Evento como `event: <tipo>` / `data: <json dos dados>`.

Ao conectar, manda um comentário SSE na hora e reenvia a última resposta gravada como
`message_done` com `reenvio: true`: é assim que o front se recupera de uma queda sem perder a
resposta. O comentário existe porque o BFF do Next só repassa os cabeçalhos junto com o
primeiro byte; numa Conversa nova, sem ele, o front esperaria o ping de 15 s para considerar o
stream aberto e postar a primeira mensagem. A conexão do pool é usada
só para essa leitura inicial e devolvida na hora; o LISTEN tem conexão própria, que dura
enquanto o navegador estiver ouvindo. Como o Postgres tem um número fixo de conexões, há um teto de
streams por usuário e por processo.
"""

import json
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Request
from psycopg_pool import ConnectionPool
from sse_starlette import EventSourceResponse, ServerSentEvent
from starlette.concurrency import run_in_threadpool

from horatio.api.cliente import conversa_do_cliente
from horatio.api.dependencias import Configuracao, Pool, UsuarioId, exigir_sessao
from horatio.conversas.conversas import Mensagem, ultima_mensagem_do_assistente
from horatio.fila.eventos import Escuta, canal

# Cinco abas de cada pessoa. O total deixa folga para o pool e o worker nas 100 do Postgres.
STREAMS_POR_USUARIO = 5
STREAMS_POR_PROCESSO = 60


class Vagas:
    """Os streams abertos neste processo. Só o laço do asyncio usa, então dispensa trava."""

    def __init__(self) -> None:
        self._abertos: Counter[str] = Counter()

    def ocupar(self, usuario_id: str) -> None:
        if (
            self._abertos[usuario_id] >= STREAMS_POR_USUARIO
            or self._abertos.total() >= STREAMS_POR_PROCESSO
        ):
            raise HTTPException(
                status_code=429,
                detail="Conversas demais abertas ao mesmo tempo. Feche uma aba e tente de novo.",
                headers={"Retry-After": "10"},
            )
        self._abertos[usuario_id] += 1

    def liberar(self, usuario_id: str) -> None:
        self._abertos[usuario_id] -= 1
        if self._abertos[usuario_id] <= 0:
            del self._abertos[usuario_id]


router = APIRouter(dependencies=[Depends(exigir_sessao)])


def _estado_inicial(
    pool: ConnectionPool, conversa_id: str, usuario_id: str
) -> tuple[str, Mensagem | None]:
    with pool.connection() as conn:
        conversa = conversa_do_cliente(conn, conversa_id, usuario_id)
        return conversa.id, ultima_mensagem_do_assistente(conn, conversa.id)


@router.get("/conversas/{conversa_id}/stream")
async def stream(
    request: Request, config: Configuracao, pool: Pool, usuario_id: UsuarioId, conversa_id: str
):
    conversa_id, ultima = await run_in_threadpool(_estado_inicial, pool, conversa_id, usuario_id)

    # O LISTEN acontece antes da resposta: quando o front recebe os headers, nenhum evento
    # publicado dali em diante se perde.
    vagas: Vagas = request.app.state.streams
    vagas.ocupar(usuario_id)
    escuta = Escuta(config.database_url, canal(conversa_id))
    try:
        await escuta.abrir()
    except BaseException:
        vagas.liberar(usuario_id)
        await escuta.fechar()
        raise
    aberto = True

    async def fechar() -> None:
        # Chega aqui pelo fim do gerador e pela queda do navegador; a vaga volta uma vez só.
        nonlocal aberto
        if aberto:
            aberto = False
            vagas.liberar(usuario_id)
            await escuta.fechar()

    async def eventos():
        try:
            yield ServerSentEvent(comment="conectado")
            if ultima is not None:
                reenvio = {
                    "mensagem_id": ultima.id,
                    "conteudo": ultima.conteudo,
                    "avaliavel": ultima.avaliavel,
                    "reenvio": True,
                }
                yield ServerSentEvent(event="message_done", data=json.dumps(reenvio))
            async for evento in escuta:
                yield ServerSentEvent(event=evento.tipo, data=json.dumps(evento.dados))
        finally:
            await fechar()

    async def ao_desconectar(_mensagem) -> None:
        await fechar()

    return EventSourceResponse(eventos(), client_close_handler_callable=ao_desconectar)
