"""O teto de streams: cada um segura uma conexão do Postgres."""

import pytest
from fastapi import HTTPException

from horatio.api.sse import STREAMS_POR_PROCESSO, STREAMS_POR_USUARIO, Vagas


def test_cada_usuario_tem_um_teto_e_fechar_devolve_a_vaga():
    vagas = Vagas()
    for _ in range(STREAMS_POR_USUARIO):
        vagas.ocupar("a")
    with pytest.raises(HTTPException) as erro:
        vagas.ocupar("a")
    assert erro.value.status_code == 429
    vagas.ocupar("b")
    vagas.liberar("a")
    vagas.ocupar("a")


def test_o_processo_tambem_tem_um_teto():
    vagas = Vagas()
    for i in range(STREAMS_POR_PROCESSO):
        vagas.ocupar(f"u{i}")
    with pytest.raises(HTTPException):
        vagas.ocupar("mais-um")
