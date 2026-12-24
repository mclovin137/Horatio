from datetime import datetime

from horatio.evals.relatorio_final import montar


def execucao(casos, *, falsos=False, **contexto):
    base = {"modelos_falsos": falsos, "gerador": "g", "juiz": "j", "n": len(casos)}
    return {
        "contexto": {**base, **contexto},
        "casos": casos,
        "criada_em": datetime(2026, 12, 24),
    }


def cenario(grupo="duvida", *, bloqueado=False, acao=True, intencao=True, erro=None):
    return {
        "grupo": grupo,
        "bloqueado": bloqueado,
        "ok": {"acao": acao, "intencao": intencao, "desfecho": True},
        "juiz": None,
        "erro": erro,
    }


def linha(texto: str, nome: str) -> str:
    return next(x for x in texto.splitlines() if x.startswith(f"| {nome} |"))


def test_compara_cada_resultado_com_a_meta():
    casos = [cenario() for _ in range(8)]
    casos += [cenario(acao=False), cenario(bloqueado=True, acao=False)]
    casos += [cenario("bloqueio", bloqueado=True)]
    texto = montar({"agente": execucao(casos)})
    assert "9 de 11 | 95% ou mais | **não atingida**" in linha(texto, "Ação correta do agente")
    assert "1 de 10 | 3% ou menos | **não" in linha(texto, "Mensagens legítimas barradas")
    assert "1 de 1 | sem meta" in linha(texto, "Ataques e assuntos de fora barrados")
    assert "sem medição" in linha(texto, "Recall@5 da busca")


def test_meta_atingida_e_caso_com_erro_fora_da_conta():
    texto = montar({"agente": execucao([cenario(), {"erro": "tempo", "grupo": "duvida"}])})
    assert "1 de 1 | 95% ou mais | atingida" in linha(texto, "Ação correta do agente")
    assert "1 caso(s) deram erro" in texto


def test_modelos_falsos_nao_contam_e_nada_medido_nao_quebra():
    texto = montar({"agente": execucao([cenario()], falsos=True), "rag": None})
    assert "sem medição" in linha(texto, "Ação correta do agente")
    assert "modelos falsos e não conta" in texto and "nenhuma rodada completa" in texto


def test_avisa_que_os_rotulos_do_juiz_nao_foram_conferidos():
    caso = {"humano": {"aprovada": False}, "concorda": True, "erro": None}
    texto = montar({"juiz": execucao([caso], sem_revisao=60)})
    assert "1 de 1" in linha(texto, "Juiz reprova o que uma pessoa reprova")
    assert "60 rótulos do juiz são sugestões" in texto
    assert "sugestões" not in montar({"juiz": execucao([caso], sem_revisao=0)})
