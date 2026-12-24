"""Roteador: uma pergunta de escolha ao Jev com três intenções."""

from horatio.nucleo.falsos import JevFalso
from horatio.regras import PerguntaDeEscolha
from horatio.roteador.roteador import rotear


def test_rotear_devolve_a_escolha_do_jev():
    jev = JevFalso(choices={"intencao": "transacao"})

    roteamento = rotear(jev, "cadê meu pedido?")

    assert roteamento.intencao == "transacao"
    assert roteamento.confianca == 1.0
    assert roteamento.probabilidades == {"duvida": 0.0, "transacao": 1.0, "quer_humano": 0.0}


def test_rotear_faz_uma_chamada_com_uma_escolha_de_tres_opcoes():
    jev = JevFalso(choices={"intencao": "quer_humano"})

    rotear(jev, "cansei disso aqui")

    assert len(jev.chamadas) == 1
    estado, perguntas = jev.chamadas[0]
    assert set(perguntas) == {"intencao"}
    assert isinstance(perguntas["intencao"], PerguntaDeEscolha)
    assert list(perguntas["intencao"].opcoes) == ["duvida", "transacao", "quer_humano"]
    assert estado["mensagem_do_cliente"] == "cansei disso aqui"


def test_rotear_inclui_resumo_das_memorias_no_estado():
    jev = JevFalso()
    episodios = [{"desfecho": "Escalada", "acoes": ["rastrear_embarque"], "data": "d"}]

    rotear(jev, "continua", episodios=episodios, ultima_resposta="Posso ajudar em algo mais?")

    estado, _ = jev.chamadas[0]
    assert estado["conversas_anteriores"] == "rastrear_embarque (desfecho: Escalada)"
    assert estado["ultima_resposta_do_chatbot"] == "Posso ajudar em algo mais?"


def test_rotear_padrao_e_duvida():
    assert rotear(JevFalso(), "qual o prazo de troca?").intencao == "duvida"


def test_o_obvio_nao_gasta_o_decisor():
    jev = JevFalso()

    assert rotear(jev, "3526" * 11).intencao == "transacao"
    assert rotear(jev, "quero falar com um atendente").intencao == "quer_humano"
    assert rotear(jev, "me passa pra um humano, por favor").intencao == "quer_humano"
    assert jev.chamadas == []

    rotear(jev, "o atendente anterior foi ótimo")
    assert len(jev.chamadas) == 1
