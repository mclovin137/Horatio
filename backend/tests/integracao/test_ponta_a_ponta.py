"""Ponta a ponta com Postgres real: fila → worker → ExecutorDoGrafo (modelos falsos) →
checkpointer e Store do LangGraph, Chamados e mensagens gravadas. Só os modelos, a busca e o Ariel
são falsos; a persistência inteira é a de produção."""

import threading
import uuid

import pytest
from langgraph.checkpoint.postgres import PostgresSaver

from horatio.acoes.chamado import ResumoDoChamado, StoreDeChamadosPostgres, resolver
from horatio.ariel.falso import ArielFalso
from horatio.composicao import montar_executor
from horatio.conversas.conversas import criar_conversa, listar_mensagens, obter_conversa
from horatio.fila.executor import ExecutorPorTipo
from horatio.fila.fila import enfileirar_mensagem, enfileirar_resposta_do_chamado
from horatio.fila.worker import processar_um_job
from horatio.grafo.construtor import Dependencias, construir_grafo
from horatio.grafo.executor import ExecutorDoGrafo
from horatio.grafo.resposta_do_chamado import ExecutorDaResposta
from horatio.memoria.store import criar_store_postgres
from horatio.nucleo.config import Config
from horatio.nucleo.falsos import JevFalso, ModeloFalso
from horatio.nucleo.modelos import FabricaDeModelos
from horatio.observabilidade.langfuse import Observabilidade
from horatio.rag.busca import RetrieverFalso
from tests.apoio import CHAMADO, CHUNK_PRAZO, SEM_PREFERENCIAS, tool_call
from tests.integracao.conftest import sessao_de

pytestmark = pytest.mark.integracao


class Sistema:
    def __init__(self, banco, pool, gerador: list, jev: JevFalso) -> None:
        self.pool = pool
        self.sessoes: list[str] = []
        config = Config(database_url=banco, modelos_falsos=True)
        self.gerador = ModeloFalso(gerador)
        self.chamados = StoreDeChamadosPostgres(pool)
        fabrica = FabricaDeModelos(
            config,
            gerador=self.gerador,
            trabalhador=ModeloFalso([SEM_PREFERENCIAS, CHAMADO]),
            jev=jev,
        )
        grafo = construir_grafo(
            Dependencias(
                config=config,
                fabrica=fabrica,
                retriever=RetrieverFalso([CHUNK_PRAZO]),
                abrir_ariel=self._abrir,
                chamados=self.chamados,
                observabilidade=Observabilidade(config),
            ),
            checkpointer=PostgresSaver(pool),
            store=criar_store_postgres(pool),
        )
        self.executor = ExecutorDoGrafo(grafo)
        self.todos = ExecutorPorTipo(
            {
                "mensagem": self.executor,
                "resposta_do_chamado": ExecutorDaResposta(grafo, self.chamados),
            }
        )
        with pool.connection() as conn:
            self.conversa_id = criar_conversa(conn, "c1")

    def _abrir(self, sessao_id: str) -> ArielFalso:
        self.sessoes.append(sessao_id)
        return ArielFalso()

    def dizer(self, texto: str) -> str:
        with self.pool.connection() as conn:
            enfileirar_mensagem(conn, self.conversa_id, str(uuid.uuid4()), texto, sessao_de("c1"))
            return self.processar(conn)

    def processar(self, conn) -> str:
        assert processar_um_job(conn, self.todos) is True
        return listar_mensagens(conn, self.conversa_id)[-1].conteudo


def test_mensagem_atravessa_fila_grafo_e_persistencia_do_langgraph(banco, pool):
    sistema = Sistema(banco, pool, ["7 dias corridos."], JevFalso(choices={"intencao": "duvida"}))

    assert sistema.dizer("por quanto tempo vale a cotação?") == "7 dias corridos."
    sistema.dizer("e depois?")

    with pool.connection() as conn:
        assert obter_conversa(conn, sistema.conversa_id).status == "resolvida"
        feitos = "SELECT count(*) AS n FROM fila_de_jobs WHERE status = 'concluido'"
        assert conn.execute(feitos).fetchone()["n"] == 2


def test_rastreia_com_a_sessao_de_quem_enviou(banco, pool):
    sistema = Sistema(
        banco,
        pool,
        [tool_call("rastrear_embarque", {"nota_fiscal": 1001}), "Está em trânsito."],
        JevFalso(choices={"intencao": "transacao"}),
    )

    assert sistema.dizer("onde está a nota 1001?") == "Está em trânsito."
    assert sistema.sessoes == ["sessao-c1"]


def test_resposta_do_atendente_chega_na_conversa_e_o_chatbot_sabe_dela(banco, pool):
    sistema = Sistema(banco, pool, ["De nada!"], JevFalso())
    sistema.dizer("quero falar com um atendente")
    [chamado] = sistema.chamados.listar()

    with pool.connection() as conn:
        with conn.transaction():
            conversa = resolver(
                conn, chamado.id, resposta="A coleta foi remarcada.", atendente="op@x.test"
            )
            enfileirar_resposta_do_chamado(conn, conversa, chamado.id)
        assert "A coleta foi remarcada." in sistema.processar(conn)
        assert resolver(conn, chamado.id, resposta="de novo", atendente="op@x.test") is None
        assert obter_conversa(conn, conversa).status == "escalada", "a resposta não é um turno"

    sistema.dizer("obrigado!")
    assert "A coleta foi remarcada." in str(sistema.gerador.chamadas[-1])
    fechado = sistema.chamados.obter(chamado.id)
    assert (fechado.status, fechado.respondido_por) == ("resolvido", "op@x.test")


def test_dois_pedidos_ao_mesmo_tempo_abrem_um_chamado_so(pool):
    store = StoreDeChamadosPostgres(pool)
    with pool.connection() as conn:
        conversa = criar_conversa(conn, "c1")
    resumo = ResumoDoChamado(resumo="r", categoria="avaria", prioridade="alta")
    achados: list[str] = []
    linhas = [
        threading.Thread(target=lambda: achados.append(store.criar(conversa, "c1", resumo, 3).id))
        for _ in range(4)
    ]
    for linha in linhas:
        linha.start()
    for linha in linhas:
        linha.join()

    assert len(achados) == 4 and len(set(achados)) == 1
    assert store.criar(conversa, "c1", resumo).id not in achados, "sem embarque é outro assunto"
    assert store.aberto(conversa, 3).id == achados[0]


def test_o_worker_de_producao_montado_responde_no_modo_demonstracao(banco, pool):
    """A montagem de verdade, sem trocar peça nenhuma: pega o que os testes por peça não veem."""
    executor = montar_executor(Config(_env_file=None, database_url=banco, modelos_falsos=True))
    with pool.connection() as conn:
        conversa = criar_conversa(conn, "c1")
        enfileirar_mensagem(conn, conversa, "m1", "onde está a nota 1001?", sessao_de("c1"))
        assert processar_um_job(conn, executor) is True
        assert listar_mensagens(conn, conversa)[-1].papel == "assistente"
        versoes = conn.execute("SELECT versoes FROM sinais_do_turno").fetchone()["versoes"]
    assert versoes["gerador"] == "falso" and versoes["indice"]
