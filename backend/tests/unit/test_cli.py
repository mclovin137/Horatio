"""Os comandos dos evals gravam a execução completa no banco, a menos de `--sem-salvar` ou
de uma rodada parcial (`--amostra`); `gerar-chave` imprime uma chave que o cofre aceita; e
`api --host ::` escuta IPv6 e IPv4 na mesma porta."""

import json
import socket
import sys
import types

import pytest
import uvicorn
from typer.testing import CliRunner

from horatio import cli
from horatio.acesso.cofre import Cofre
from horatio.evals.relatorio import Relatorio
from horatio.nucleo.config import Config

RELATORIO = Relatorio(contexto={"n": 1}, resumo={"n": 1}, casos=[])


async def _app_vazio(scope, receive, send) -> None:
    pass


def _capturar_salvos(monkeypatch) -> list:
    salvos: list = []
    monkeypatch.setattr(
        cli,
        "_salvar",
        lambda eval, relatorio, *, sem_salvar: salvos.append((eval, relatorio, sem_salvar)),
    )
    return salvos


def test_calibracao_grava_como_eval_juiz(monkeypatch):
    salvos = _capturar_salvos(monkeypatch)
    monkeypatch.setattr("horatio.evals.calibracao.rodar", lambda config, *, seed: RELATORIO)

    resultado = CliRunner().invoke(cli.evals, ["calibracao"])

    assert resultado.exit_code == 0, resultado.output
    assert salvos == [("juiz", RELATORIO, False)]


def test_sem_salvar_chega_ao_salvar(monkeypatch):
    salvos = _capturar_salvos(monkeypatch)
    monkeypatch.setattr("horatio.evals.calibracao.rodar", lambda config, *, seed: RELATORIO)

    resultado = CliRunner().invoke(cli.evals, ["calibracao", "--sem-salvar"])

    assert resultado.exit_code == 0, resultado.output
    assert salvos == [("juiz", RELATORIO, True)]


def test_rodada_parcial_do_rag_nao_e_gravada(monkeypatch):
    salvos = _capturar_salvos(monkeypatch)
    monkeypatch.setattr(
        "horatio.evals.rag.rodar", lambda config, *, so_retrieval, amostra: RELATORIO
    )

    resultado = CliRunner().invoke(cli.evals, ["rag", "--amostra", "5"])

    assert resultado.exit_code == 0, resultado.output
    assert salvos == []
    assert "não é gravada" in resultado.output


def test_amostra_zero_tambem_e_parcial(monkeypatch):
    salvos = _capturar_salvos(monkeypatch)
    monkeypatch.setattr(
        "horatio.evals.rag.rodar", lambda config, *, so_retrieval, amostra: RELATORIO
    )

    resultado = CliRunner().invoke(cli.evals, ["rag", "--amostra", "0"])

    assert resultado.exit_code == 0, resultado.output
    assert salvos == []


def test_rag_completo_grava_como_eval_rag(monkeypatch):
    salvos = _capturar_salvos(monkeypatch)
    monkeypatch.setattr(
        "horatio.evals.rag.rodar", lambda config, *, so_retrieval, amostra: RELATORIO
    )

    resultado = CliRunner().invoke(cli.evals, ["rag", "--so-retrieval"])

    assert resultado.exit_code == 0, resultado.output
    assert salvos == [("rag", RELATORIO, False)]


def test_salvar_sem_banco_avisa_e_segue(monkeypatch, capsys):
    monkeypatch.setattr(
        cli, "config", lambda: Config(database_url="postgresql://x:y@127.0.0.1:1/nada")
    )

    cli._salvar("juiz", RELATORIO, sem_salvar=False)

    assert "não gravada" in capsys.readouterr().out


def test_salvar_ignora_relatorio_vazio_e_sem_salvar(monkeypatch):
    monkeypatch.setattr(cli, "config", lambda: (_ for _ in ()).throw(AssertionError("tocou")))

    cli._salvar("rag", None, sem_salvar=False)
    cli._salvar("rag", RELATORIO, sem_salvar=True)


def test_gerar_chave_serve_ao_cofre_e_muda_a_cada_vez():
    chaves = [CliRunner().invoke(cli.app, ["gerar-chave"]).output.strip() for _ in range(2)]

    assert chaves[0] != chaves[1]
    assert Cofre(chaves[0]).abrir(Cofre(chaves[0]).guardar("cookie")) == "cookie"


def _rodada(tmp_path, nome: str, acertos: list[bool]) -> str:
    casos = [
        {
            "id": f"ag{i}",
            "grupo": "transacao",
            "erro": None,
            "ok": {"intencao": True, "acao": certo, "desfecho": True},
            "juiz": None,
        }
        for i, certo in enumerate(acertos)
    ]
    caminho = tmp_path / nome
    caminho.write_text(json.dumps({"casos": casos}), encoding="utf-8")
    return str(caminho)


def test_comparar_sai_com_erro_so_quando_piora(tmp_path):
    boa = _rodada(tmp_path, "boa.json", [True] * 10)
    ruim = _rodada(tmp_path, "ruim.json", [True] * 7 + [False] * 3)

    piorou = CliRunner().invoke(cli.evals, ["comparar", "--antes", boa, "--depois", ruim])
    melhorou = CliRunner().invoke(cli.evals, ["comparar", "--antes", ruim, "--depois", boa])

    assert piorou.exit_code == 1 and "**piorou**" in piorou.output
    assert "ag7, ag8, ag9" in piorou.output
    assert melhorou.exit_code == 0, melhorou.output


def _tem_ipv6() -> bool:
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as sock:
            sock.bind(("::1", 0))
    except OSError:
        return False
    return True


def _api_falsa(monkeypatch) -> None:
    """Troca a montagem do sistema por um app vazio, sem carregar modelos nem abrir o banco."""
    composicao = types.ModuleType("horatio.composicao")
    composicao.montar_api = lambda cfg: _app_vazio
    monkeypatch.setitem(sys.modules, "horatio.composicao", composicao)
    monkeypatch.setattr(cli, "config", lambda: Config())
    monkeypatch.setattr(cli, "_configurar_logs", lambda: None)


@pytest.mark.skipif(not _tem_ipv6(), reason="esta máquina não tem IPv6")
def test_api_em_dois_pontos_escuta_ipv6_e_ipv4_no_mesmo_socket(monkeypatch):
    """Há redes internas só com IPv6, e o healthcheck pode vir por IPv4. O asyncio abre `::`
    só para IPv6, então o comando abre o socket ele mesmo, com IPV6_V6ONLY desligado."""
    _api_falsa(monkeypatch)
    servidos = []
    monkeypatch.setattr(
        uvicorn.Server, "run", lambda self, sockets=None: servidos.append((self.config, sockets))
    )

    resultado = CliRunner().invoke(cli.app, ["api", "--host", "::", "--port", "0"])

    assert resultado.exit_code == 0, resultado.output
    [(config, [sock])] = servidos
    with sock:
        assert (config.app, config.host) == (_app_vazio, "::")
        assert sock.family == socket.AF_INET6
        assert sock.getsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY) == 0
        assert sock.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) != 0
        endereco, porta = sock.getsockname()[:2]
        assert endereco == "::"
        sock.listen()
        for destino in ("127.0.0.1", "::1"):
            with socket.create_connection((destino, porta), timeout=2):
                sock.accept()[0].close()


def test_api_em_outro_host_sobe_como_antes(monkeypatch):
    _api_falsa(monkeypatch)
    chamadas = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: chamadas.append((app, kwargs)))

    resultado = CliRunner().invoke(cli.app, ["api"])

    assert resultado.exit_code == 0, resultado.output
    assert chamadas == [(_app_vazio, {"host": "0.0.0.0", "port": 8000, "loop": "asyncio"})]
