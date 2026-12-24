"""Os sinais que o executor tira de um turno, e o texto sugerido para a revisão."""

import pytest
from langchain_core.messages import AIMessage

from horatio.conversas.revisao import esconder
from horatio.conversas.sinais import COLUNAS
from horatio.grafo.executor import ExecutorDoGrafo
from horatio.guardrails.saida import RESPOSTA_VAZIA
from horatio.nucleo.falsos import JevFalso
from tests.apoio import CHAMADO, Cenario, tool_call
from tests.unit.test_executor import job_de_mensagem


def sinais_de(cenario: Cenario, mensagem="qual o prazo?", **opcoes) -> dict:
    executor = ExecutorDoGrafo(cenario.grafo, coletar_sinais=True, **opcoes)
    return list(executor.executar(job_de_mensagem(mensagem)))[-1].dados["sinais"]


def test_turno_comum_de_duvida():
    contagem = iter([(4, 10), (5, 10)])
    sinais = sinais_de(Cenario(gerador=["Uma semana."]), contagem_do_cache=lambda: next(contagem))
    assert set(sinais) == set(COLUNAS)
    assert sinais["intencao"] == "duvida" and sinais["desfecho"] == "Resolvida"
    assert sinais["trechos"] >= 1 and sinais["documentos"] == ["cotacao_como_funciona.md"]
    assert (sinais["acertos_do_cache"], sinais["buscas"]) == (1, 0)
    assert sinais["reprovacoes"] == 0 and sinais["duracao_ms"] >= 0


@pytest.mark.parametrize(
    ("gerador", "reprovacoes", "escalada_por"),
    [(["", "Uma semana."], 1, None), (["", ""], 2, "guardrail_saida")],
)
def test_conta_cada_reprovacao(gerador, reprovacoes, escalada_por):
    sinais = sinais_de(Cenario(gerador=gerador, trabalhador=[CHAMADO]))
    assert sinais["reprovacoes"] == reprovacoes
    assert sinais["motivo_da_reprovacao"] == RESPOSTA_VAZIA
    assert sinais["escalada_por"] == escalada_por


def test_guardrail_fora_do_ar_nao_conta_como_reprovacao():
    class SemSaida(JevFalso):
        def perguntar(self, estado, perguntas):
            if "vazamento" in perguntas:
                raise TimeoutError
            return super().perguntar(estado, perguntas)

    jev = SemSaida(choices={"intencao": "duvida"})
    sinais = sinais_de(Cenario(gerador=["Uma semana."], trabalhador=[CHAMADO], jev=jev))
    assert sinais["reprovacoes"] == 0 and sinais["escalada_por"] == "guardrail_saida"


def test_turno_barrado_nao_buscou():
    sinais = sinais_de(Cenario(jev=JevFalso(nouls={"manipulacao": 1.0})))
    assert sinais["bloqueio"] == "manipulacao"
    assert sinais["trechos"] is None and sinais["acertos_do_cache"] is None


def test_sem_coleta_nao_ha_sinais():
    eventos = list(ExecutorDoGrafo(Cenario(gerador=["x"]).grafo).executar(job_de_mensagem("a?")))
    assert "sinais" not in eventos[-1].dados


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("fale com ana@cliente.test", "fale com [E-MAIL]"),
        ("ligue 62 99999-1234 ou (62) 3333-1234", "ligue [TELEFONE] ou [TELEFONE]"),
        ("dia 15/01/2027 às 09:30", "dia 15/01/2027 às 09:30"),
        ("CT-e " + "3526" * 11, "CT-e " + "3526" * 11),
        ("cpf 123.456.789-09", "cpf [CPF MASCARADO]"),
    ],
)
def test_esconde_dado_pessoal(texto, esperado):
    assert esconder(texto) == esperado


def test_resposta_reprovada_duas_vezes_vai_a_parte_e_nunca_nos_sinais():
    jev = JevFalso(choices={"intencao": "duvida"}, nouls={"promessa_indevida": 1.0})
    cenario = Cenario(
        gerador=["foi culpa deles", "foi culpa deles 2"], trabalhador=[CHAMADO], jev=jev
    )
    executor = ExecutorDoGrafo(cenario.grafo, coletar_sinais=True)
    dados = list(executor.executar(job_de_mensagem("de quem é a falha?")))[-1].dados
    assert dados["reprovada"] == "foi culpa deles 2"
    assert "culpa" not in str(dados["sinais"]) and "culpa" not in dados["conteudo"]


def test_detalhes_trazem_os_trechos_e_as_acoes_do_turno():
    executor = ExecutorDoGrafo(Cenario(gerador=["ok"]).grafo, coletar_sinais=True)
    da_duvida = list(executor.executar(job_de_mensagem("e a cotação?")))[-1].dados["detalhes"]
    assert da_duvida["trechos"][0]["documento"] == "cotacao_como_funciona.md"
    assert da_duvida["chamadas"] == []

    cenario = Cenario(
        gerador=[tool_call("rastrear_embarque", {"nota_fiscal": 1001}), "Está em trânsito."],
        jev=JevFalso(choices={"intencao": "transacao"}),
    )
    executor = ExecutorDoGrafo(cenario.grafo, coletar_sinais=True)
    fim = list(executor.executar(job_de_mensagem("onde está a nota 1001?")))[-1].dados
    [chamada] = fim["detalhes"]["chamadas"]
    assert chamada["nome"] == "rastrear_embarque" and chamada["args"] == {"nota_fiscal": 1001}
    assert "em trânsito" in chamada["resultado"]
    assert fim["sinais"]["primeiro_token_ms"] >= 0


def test_tokens_somam_todas_as_chamadas_do_turno():
    def com_uso(texto: str) -> AIMessage:
        uso = {"input_tokens": 100, "output_tokens": 7, "total_tokens": 107}
        return AIMessage(texto, usage_metadata=uso, response_metadata={"model_name": "m"})

    cenario = Cenario(gerador=[com_uso(""), com_uso("Uma semana.")])
    sinais = sinais_de(cenario)

    assert (sinais["tokens_entrada"], sinais["tokens_saida"]) == (200, 14)
    assert sinais_de(Cenario())["tokens_entrada"] is None, "sem informação não é zero"
