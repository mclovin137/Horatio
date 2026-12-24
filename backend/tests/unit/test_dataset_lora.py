import json

from horatio.conversas.revisao import CasoRevisado
from horatio.evals.dataset_lora import exportar


def revisado(i, veredito="aprovada", resposta="Vale 7 dias.", certa=None, pergunta=None):
    return CasoRevisado(f"m{i}", veredito, pergunta or f"p{i}?", resposta, "c", None, certa)


def test_so_entra_resposta_certa_e_sem_dado_pessoal(tmp_path):
    casos = [
        revisado(1, pergunta="sou ana@x.test, e a cotação?"),
        revisado(2, "reprovada", "Uns 15 dias.", certa="Vale 7 dias corridos."),
        revisado(3, "reprovada", "Sei lá."),
        revisado(4, pergunta="SOU ANA@x.test, e a cotação?"),
    ]

    contagem = exportar(casos, tmp_path)

    linhas = [
        json.loads(linha)
        for nome in ("treino.jsonl", "validacao.jsonl")
        for linha in (tmp_path / nome).read_text(encoding="utf-8").splitlines()
    ]
    assert contagem == {"treino.jsonl": 1, "validacao.jsonl": 1}, "a repetida entra uma vez"
    texto = json.dumps(linhas, ensure_ascii=False)
    assert "@x.test" not in texto and "[E-MAIL]" in texto
    assert "Vale 7 dias corridos." in texto and "15 dias" not in texto and "Sei lá" not in texto
    assert [m["role"] for m in linhas[0]["messages"]] == ["system", "user", "assistant"]


def test_sem_casos_grava_arquivos_vazios(tmp_path):
    assert exportar([], tmp_path) == {"validacao.jsonl": 0, "treino.jsonl": 0}
