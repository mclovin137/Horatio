"""Cache da busca: a mesma pergunta não passa duas vezes pelos modelos.

Guarda os trechos encontrados, e nunca a resposta: a resposta depende de quem pergunta e da
conversa, e passa pelo Guardrail de saída em todo turno. A chave junta tudo o que muda o resultado:

- a pergunta, sem diferença de maiúsculas, espaços e pontuação final;
- o público, para um Cliente nunca receber o que foi achado para a equipe;
- o dia, porque um documento passa a valer ou vence numa data;
- a versão da base, que a ingestão troca, e a configuração da busca.

Só vale a pergunta igual. Aceitar uma "parecida" trocaria "o Farol cobre?" por "o Duna cobre?".
Se o cache falhar, a busca acontece como se ele não existisse.
"""

import hashlib
import json
import logging
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import psycopg
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from horatio.rag.busca import RetrieverQdrant
from horatio.rag.chunkers import Chunk
from horatio.rag.filtro import Publico

log = logging.getLogger(__name__)


def normalizar(pergunta: str) -> str:
    return " ".join(pergunta.casefold().split()).rstrip(" ?!.…")


def limpar(conn: psycopg.Connection) -> int:
    return conn.execute("DELETE FROM cache_da_busca").rowcount


class RetrieverComCache:
    def __init__(
        self,
        retriever: RetrieverQdrant,
        pool: ConnectionPool,
        *,
        configuracao: dict[str, Any],
        validade: timedelta,
        versao: Callable[[], str | None],
    ) -> None:
        self.retriever = retriever
        self._pool = pool
        self._configuracao = configuracao
        self._validade = validade
        self._versao = versao
        self.acertos = 0
        self.buscas = 0

    @property
    def colecao(self) -> str:
        return self.retriever.colecao

    def aquecer(self) -> None:
        self.retriever.aquecer()

    def buscar(self, pergunta: str, *, k: int = 5, publico: Publico = "cliente") -> list[Chunk]:
        chave = self._chave(pergunta, k, publico)
        if chave and (guardados := self._ler(chave)) is not None:
            self.acertos += 1
            return guardados
        self.buscas += 1
        # Um contador, e não uma marca, porque duas ações do mesmo turno buscam em paralelo.
        perdidos = self.retriever.filtros_perdidos
        chunks = self.retriever.buscar(pergunta, k=k, publico=publico)
        # Não é guardada a lista vazia, nem a busca que perdeu o filtro por uma falha do modelo, nem
        # a que pegou uma ingestão no meio: a chave de depois da busca já não é a mesma.
        inteira = chunks and self.retriever.filtros_perdidos == perdidos
        if chave and inteira and self._chave(pergunta, k, publico) == chave:
            self._guardar(chave, chunks)
        return chunks

    def _chave(self, pergunta: str, k: int, publico: Publico) -> str | None:
        try:
            versao = self._versao()
        except Exception:  # noqa: BLE001 - o cache nunca pode derrubar a busca
            log.warning("versão da base indisponível; busca sem cache", exc_info=True)
            return None
        if versao is None:  # base em ingestão, ou indexada antes de existir o cache
            return None
        partes = [
            normalizar(pergunta),
            k,
            publico,
            self.retriever.hoje().isoformat(),
            versao,
            self._configuracao,
        ]
        texto = json.dumps(partes, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(texto.encode()).hexdigest()

    def _ler(self, chave: str) -> list[Chunk] | None:
        try:
            with self._pool.connection() as conn:
                linha = conn.execute(
                    "SELECT trechos FROM cache_da_busca WHERE chave = %s AND vence_em > now()",
                    (chave,),
                ).fetchone()
        except Exception:  # noqa: BLE001
            log.warning("leitura do cache da busca falhou", exc_info=True)
            return None
        return [Chunk.model_validate(t) for t in linha["trechos"]] if linha else None

    def _guardar(self, chave: str, chunks: list[Chunk]) -> None:
        try:
            with self._pool.connection() as conn:
                conn.execute("DELETE FROM cache_da_busca WHERE vence_em <= now()")
                conn.execute(
                    "INSERT INTO cache_da_busca (chave, trechos, vence_em) "
                    "VALUES (%s, %s, now() + %s) ON CONFLICT (chave) DO UPDATE "
                    "SET trechos = excluded.trechos, vence_em = excluded.vence_em",
                    (chave, Jsonb([c.model_dump() for c in chunks]), self._validade),
                )
        except Exception:  # noqa: BLE001
            log.warning("gravação no cache da busca falhou", exc_info=True)
