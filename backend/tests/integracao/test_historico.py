"""O prazo do histórico num Postgres real: o que sai, o que fica e o que ainda não pode sair."""

import threading
import uuid

import pytest
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.postgres import PostgresSaver
from typer.testing import CliRunner

from horatio import cli
from horatio.composicao import montar_manutencao
from horatio.conversas.conversas import criar_conversa
from horatio.conversas.historico import Prazos, Situacao, apagar_vencidas, situacao
from horatio.fila.executor import ExecutorFalso
from horatio.fila.fila import enfileirar_mensagem
from horatio.fila.worker import rodar_worker
from horatio.memoria.store import criar_store_postgres, namespace_episodica, namespace_procedural
from horatio.nucleo.config import Config
from horatio.nucleo.falsos import JevFalso
from tests.integracao.conftest import sessao_de
from tests.integracao.test_ponta_a_ponta import Sistema

pytestmark = pytest.mark.integracao

PRAZO = Prazos(dias=180)
# Texto que só existe na conversa: depois de apagar, não pode sobrar em tabela nenhuma.
SEGREDO = "carga-da-acme"


@pytest.fixture
def conn(pool):
    with pool.connection() as conexao:
        yield conexao


def envelhecer(conn, conversa_id: str, dias: int) -> None:
    conn.execute(
        "UPDATE conversas SET atualizada_em = now() - make_interval(days => %s) WHERE id = %s",
        (dias, conversa_id),
    )


def antiga(conn, *, dias=181, chamado=False) -> str:
    conversa_id = criar_conversa(conn, "c1")
    if chamado:
        conn.execute(
            "INSERT INTO chamados (conversa_id, usuario_id, resumo, categoria, prioridade, "
            "status, resposta, resolvido_em) "
            "VALUES (%s, 'c1', 'r', 'avaria', 'alta', 'resolvido', 'ok', now())",
            (conversa_id,),
        )
    envelhecer(conn, conversa_id, dias)
    return conversa_id


def ids(conn) -> set[str]:
    return {linha["id"] for linha in conn.execute("SELECT id::text FROM conversas").fetchall()}


def onde_aparece(conn, *textos: str) -> set[str]:
    """As tabelas, todas, com algum dos textos em qualquer coluna, inclusive nas binárias."""
    tabelas = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()
    achadas = set()
    for linha in tabelas:
        nome = linha["tablename"]
        for registro in conn.execute(f'SELECT * FROM "{nome}"').fetchall():
            tudo = " ".join(
                bytes(v).decode("utf-8", "ignore") if isinstance(v, bytes | memoryview) else str(v)
                for v in registro.values()
            )
            if any(texto in tudo for texto in textos):
                achadas.add(nome)
    return achadas


def test_nao_sobra_rastro_da_conversa_em_nenhuma_tabela(banco, pool, conn):
    sistema = Sistema(banco, pool, [f"Sobre {SEGREDO}: uma semana."], JevFalso())
    sistema.executor.coletar_sinais = True
    sistema.dizer(f"tenho {SEGREDO}, qual o prazo do retorno?")
    mensagem = conn.execute("SELECT mensagem_id::text AS id FROM sinais_do_turno").fetchone()["id"]
    conn.execute(
        "INSERT INTO revisoes_de_eval (mensagem_id, veredito, pergunta, resposta, critica, "
        "apaga_em) VALUES (%s, 'aprovada', %s, 'r', 'c', now() + interval '1 day')",
        (mensagem, SEGREDO),
    )
    store = criar_store_postgres(pool)
    store.put(namespace_episodica("ana@x.test"), sistema.conversa_id, {"desfecho": "Resolvida"})
    store.put(namespace_episodica("ana@x.test"), str(uuid.uuid4()), {"desfecho": "outra"})
    store.put(namespace_procedural("ana@x.test"), "instrucoes", {"texto": "fale devagar"})
    antes = onde_aparece(conn, SEGREDO, sistema.conversa_id)
    assert {"mensagens", "fila_de_jobs", "revisoes_de_eval", "store", "checkpoints"} <= antes

    envelhecer(conn, sistema.conversa_id, 181)
    assert apagar_vencidas(conn, PRAZO) == 1

    assert onde_aparece(conn, SEGREDO, sistema.conversa_id, mensagem) == set()
    assert len(store.search(namespace_episodica("ana@x.test"))) == 1
    assert store.get(namespace_procedural("ana@x.test"), "instrucoes") is not None


def test_a_conversa_vizinha_continua_inteira(banco, pool, conn):
    sistema = Sistema(banco, pool, ["Até 30 dias.", "Sim."], JevFalso())
    sistema.dizer("qual o prazo do retorno?")
    velha = antiga(conn)
    apagar_vencidas(conn, PRAZO)
    assert ids(conn) == {sistema.conversa_id} and velha not in ids(conn)
    estado = PostgresSaver(conn).get_tuple({"configurable": {"thread_id": sistema.conversa_id}})
    mensagens = estado.checkpoint["channel_values"]["messages"]
    assert any(isinstance(m, HumanMessage) for m in mensagens)
    assert sistema.dizer("vale para todos?") == "Sim."


def test_so_vence_a_parada_alem_do_prazo_e_zero_desliga(conn):
    nova, velha = antiga(conn, dias=179), antiga(conn)
    assert apagar_vencidas(conn, Prazos(dias=0)) == 0
    assert apagar_vencidas(conn, PRAZO) == 1
    assert ids(conn) == {nova} and velha not in ids(conn)


def test_conversa_com_chamado_so_sai_com_prazo_proprio(conn):
    com_chamado = antiga(conn, dias=400, chamado=True)
    antiga(conn)
    assert situacao(conn, PRAZO) == Situacao(conversas=2, vencidas=1, guardadas_por_chamado=1)
    apagar_vencidas(conn, PRAZO)
    assert ids(conn) == {com_chamado}
    assert apagar_vencidas(conn, Prazos(dias=180, com_chamado=500)) == 0
    assert apagar_vencidas(conn, Prazos(dias=180, com_chamado=365)) == 1
    assert conn.execute("SELECT count(*) AS n FROM chamados").fetchone()["n"] == 0


def test_chamado_em_aberto_segura_a_conversa(conn):
    esperando = antiga(conn, chamado=True, dias=1000)
    conn.execute("UPDATE chamados SET status = 'aberto', resposta = NULL, resolvido_em = NULL")
    prazos = Prazos(dias=180, com_chamado=365)
    assert apagar_vencidas(conn, prazos) == 0, "a resposta do atendente ainda vai chegar"
    conn.execute("UPDATE chamados SET status = 'resolvido', resposta = 'ok', resolvido_em = now()")
    assert ids(conn) == {esperando}
    assert apagar_vencidas(conn, prazos) == 1


def test_mensagem_na_fila_segura_a_conversa_mas_job_abandonado_nao(conn):
    na_fila, abandonada = antiga(conn), antiga(conn)
    for conversa_id in (na_fila, abandonada):
        enfileirar_mensagem(conn, conversa_id, conversa_id, "oi", sessao_de("c1"))
        envelhecer(conn, conversa_id, 181)
    conn.execute(
        "UPDATE fila_de_jobs SET status = 'processando', iniciado_em = now() - interval '2 days' "
        "WHERE conversa_id = %s",
        (abandonada,),
    )
    apagar_vencidas(conn, PRAZO)
    assert ids(conn) == {na_fila}


def test_conversa_travada_por_outra_conexao_e_pulada(pool, conn):
    travada, livre = antiga(conn), antiga(conn)
    with pool.connection() as outra, outra.transaction():
        outra.execute("SELECT 1 FROM conversas WHERE id = %s FOR UPDATE", (travada,))
        assert apagar_vencidas(conn, PRAZO) == 1
    assert ids(conn) == {travada} and livre not in ids(conn)


def test_falha_no_meio_nao_deixa_conversa_pela_metade(conn, monkeypatch):
    velha = antiga(conn)
    enfileirar_mensagem(conn, velha, "m1", "oi", sessao_de("c1"))
    conn.execute("UPDATE fila_de_jobs SET status = 'concluido'")
    envelhecer(conn, velha, 181)

    def quebrar(*_):
        raise RuntimeError("checkpoint indisponível")

    monkeypatch.setattr(PostgresSaver, "delete_thread", quebrar)
    with pytest.raises(RuntimeError):
        apagar_vencidas(conn, PRAZO)
    assert ids(conn) == {velha}
    assert conn.execute("SELECT count(*) AS n FROM mensagens").fetchone()["n"] == 1


def test_worker_limpa_em_lotes_e_continua_atendendo(banco, conn, monkeypatch):
    monkeypatch.setattr("horatio.conversas.historico.LOTE", 2)
    monkeypatch.setattr("horatio.conversas.historico.apagar_vencidas.__kwdefaults__", {"lote": 2})
    for _ in range(5):
        antiga(conn)
    limpar = montar_manutencao(Config(database_url=banco, modelos_falsos=True))
    parar, rodadas = threading.Event(), []

    def manutencao(c):
        rodadas.append(1)
        if len(rodadas) == 1:
            raise RuntimeError("a limpeza falhou uma vez")
        continua = limpar(c)
        if not continua:
            parar.set()
        return continua

    monkeypatch.setattr("horatio.fila.worker.INTERVALO_DA_MANUTENCAO", 0.0)
    rodar_worker(banco, ExecutorFalso([]), intervalo=0.05, parar=parar, manutencao=manutencao)
    assert ids(conn) == set() and len(rodadas) == 4


def test_comandos(banco, conn, monkeypatch):
    monkeypatch.setattr(cli, "config", lambda: Config(database_url=banco, modelos_falsos=True))
    antiga(conn)
    rodar = CliRunner().invoke
    assert "serão apagadas: 1" in rodar(cli.app, ["historico", "situacao"]).output
    assert rodar(cli.app, ["historico", "apagar"], input="n\n").exit_code == 1
    assert len(ids(conn)) == 1
    assert "apagadas: 1" in rodar(cli.app, ["historico", "apagar", "--sim"]).output
    assert ids(conn) == set()
