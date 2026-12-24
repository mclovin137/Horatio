"""O que sai para o Langfuse por padrão: números e nomes do sistema, nunca texto de Conversa."""

from horatio.nucleo.config import Config
from horatio.observabilidade.langfuse import OCULTO, ocultar_textos


def test_oculta_texto_em_qualquer_nivel_e_mantem_numeros_e_nomes_do_sistema():
    dado = {
        "mensagem": "minha carga sumiu",
        "probabilidades": {"manipulacao": 0.8},
        "prompt_nome": "agente",
        "intencao": "transacao",
        "messages": [{"content": "sou da Acme", "tokens": 12}, ("Acme", True, None)],
    }
    assert ocultar_textos(data=dado) == {
        "mensagem": OCULTO,
        "probabilidades": {"manipulacao": 0.8},
        "prompt_nome": "agente",
        "intencao": "transacao",
        "messages": [{"content": OCULTO, "tokens": 12}, [OCULTO, True, None]],
    }


def test_objeto_desconhecido_ou_dicionario_sob_chave_visivel_tambem_e_ocultado():
    class Mensagem:
        conteudo = "sou da Acme"

    assert ocultar_textos(data=Mensagem()) == OCULTO
    assert ocultar_textos(data={"motivo": {"x": "sou da Acme"}}) == {"motivo": {"x": OCULTO}}


def test_por_padrao_o_conteudo_nao_vai():
    assert Config(_env_file=None).langfuse_conteudo is False
    assert Config(_env_file=None).tokens_antes_do_guardrail is False
