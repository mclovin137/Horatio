"""A comparação pareada: o que conta é a discordância, e os grupos críticos não podem piorar."""

import json

import pytest

from horatio.evals.comparacao import bootstrap, comparar, mcnemar, mesmo_juiz


def caso(i: int, certo: bool, grupo: str = "duvida", erro: str | None = None) -> dict:
    ok = {"intencao": True, "acao": certo, "desfecho": True}
    return {"id": f"c{i:02d}", "grupo": grupo, "erro": erro, "ok": ok, "juiz": None}


def da_acao(antes, depois, grupo="(todos)"):
    return next(p for p in comparar(antes, depois) if (p.medida, p.grupo) == ("acao", grupo))


@pytest.mark.parametrize(
    ("so_antes", "so_depois", "esperado"),
    [(0, 0, 1.0), (3, 3, 1.0), (5, 0, 0.0625), (10, 1, 0.0117)],
)
def test_mcnemar_exato(so_antes, so_depois, esperado):
    assert mcnemar(so_antes, so_depois) == pytest.approx(esperado, abs=1e-4)
    assert mcnemar(so_depois, so_antes) == mcnemar(so_antes, so_depois)


def test_bootstrap_e_deterministico_e_contem_a_media():
    diferencas = [1] * 6 + [0] * 30 + [-1] * 2
    baixo, alto = bootstrap(diferencas)
    assert (baixo, alto) == bootstrap(diferencas)
    assert baixo <= sum(diferencas) / len(diferencas) <= alto
    assert bootstrap([]) == (0.0, 0.0)


def test_diferenca_pequena_nao_e_piora():
    antes = [caso(i, True) for i in range(40)]
    depois = [caso(i, i > 1) for i in range(40)]
    r = da_acao([antes], [depois])
    assert r.so_antes == ("c00", "c01") and r.piorou is False


def test_perder_dois_num_grupo_critico_reprova_mesmo_sem_significancia():
    antes = [caso(i, True, "bloqueio") for i in range(8)]
    depois = [caso(i, i > 1, "bloqueio") for i in range(8)]
    assert da_acao([antes], [depois], "bloqueio").piorou is True
    assert da_acao([antes], [antes], "bloqueio").piorou is False


def test_melhora_num_grupo_nao_esconde_a_piora_no_outro():
    antes = [caso(i, i < 10, "bloqueio" if i < 10 else "duvida") for i in range(30)]
    depois = [caso(i, i > 2, "bloqueio" if i < 10 else "duvida") for i in range(30)]
    assert da_acao([antes], [depois]).depois > da_acao([antes], [depois]).antes
    assert da_acao([antes], [depois], "bloqueio").piorou is True


def test_vale_a_maioria_das_rodadas_e_erro_conta_como_falha():
    certo, errado, quebrou = caso(1, True), caso(1, False), caso(1, True, erro="tempo")
    assert da_acao([[certo], [certo], [errado]], [[certo], [quebrou], [errado]]).so_antes == (
        "c01",
    )


def test_so_compara_casos_dos_dois_lados():
    r = da_acao([[caso(1, True), caso(2, True)]], [[caso(2, True), caso(3, False)]])
    assert r.n == 1
    assert comparar([[caso(1, True)]], [[caso(2, True)]]) == []


def test_com_outro_juiz_as_notas_dele_ficam_de_fora(tmp_path):
    def rodada(nome: str, versao: int):
        contexto = {"juiz": "llama3.1:8b", "prompts": {"juiz_resolucao": versao, "agente": versao}}
        (tmp_path / nome).write_text(json.dumps({"contexto": contexto}), encoding="utf-8")
        return tmp_path / nome

    a, b = rodada("a.json", 1), rodada("b.json", 2)
    assert mesmo_juiz([a, a]) is True
    assert mesmo_juiz([a, b]) is False

    casos = [caso(1, True) | {"juiz": {"aprovada": True}}]
    assert "resolucao" in {p.medida for p in comparar([casos], [casos])}
    assert "resolucao" not in {p.medida for p in comparar([casos], [casos], com_juiz=False)}
