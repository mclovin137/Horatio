"""Quem abre o stream e some em seguida não pode derrubar a API. Roda o comando de verdade, porque
a falha era do laço de eventos que ele escolhia, e não do app."""

import os
import signal
import socket
import subprocess
import sys
import time

import httpx
import pytest

from horatio.conversas.conversas import criar_conversa
from tests.integracao.apoio_sse import _porta_livre
from tests.integracao.conftest import CHAVE

pytestmark = pytest.mark.integracao

QUEDAS = 80


@pytest.fixture
def api_no_ar(banco):
    porta = _porta_livre()
    ambiente = os.environ | {
        "DATABASE_URL": banco,
        "CHAVE_DAS_SESSOES": CHAVE,
        "MODELOS_FALSOS": "true",
        "BFF_SEGREDO": "",
    }
    comando = "from horatio.cli import app; app()"
    processo = subprocess.Popen(
        [sys.executable, "-c", comando, "api", "--host", "127.0.0.1", "--port", str(porta)],
        env=ambiente,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(150):
            try:
                httpx.get(f"http://127.0.0.1:{porta}/acesso/eu")
                break
            except httpx.TransportError:
                time.sleep(0.1)
        yield processo, porta
    finally:
        processo.send_signal(signal.SIGKILL)
        processo.wait()


def test_abrir_e_largar_o_stream_nao_derruba_a_api(api_no_ar, pool, sessao_do_cliente):
    processo, porta = api_no_ar
    with pool.connection() as conn:
        conversa = criar_conversa(conn, "c1")
    caminho = f"/conversas/{conversa}/stream"
    pedido = (
        f"GET {caminho} HTTP/1.1\r\nHost: x\r\n"
        f"Authorization: {sessao_do_cliente['Authorization']}\r\n\r\n"
    ).encode()
    for i in range(QUEDAS):
        with socket.create_connection(("127.0.0.1", porta), timeout=5) as conexao:
            conexao.sendall(pedido)
            time.sleep((i % 10) * 0.003)
    time.sleep(1)

    assert processo.poll() is None, "a API morreu"
    # E as vagas voltaram: quem ficar consegue ouvir.
    url = f"http://127.0.0.1:{porta}{caminho}"
    with httpx.stream("GET", url, headers=sessao_do_cliente, timeout=5) as resposta:
        assert resposta.status_code == 200
