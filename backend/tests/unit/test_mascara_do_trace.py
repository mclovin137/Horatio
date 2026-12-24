"""O que sai para o Langfuse por padrão: números e nomes do sistema, nunca texto de Conversa."""

from horatio.nucleo.config import Config
from horatio.observabilidade.langfuse import OCULTO, _classe_do_callback, ocultar_textos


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


def test_frase_em_chave_visivel_tambem_e_ocultada():
    chamada = {"tool_calls": [{"name": "abrir_chamado", "args": {"motivo": "a Acme sumiu"}}]}
    assert "Acme" not in str(ocultar_textos(data=chamada))
    assert ocultar_textos(data={"motivo": "62999991234"}) == {"motivo": OCULTO}
    assert ocultar_textos(data={"prompt_versao": "1"}) == {"prompt_versao": "1"}
    assert ocultar_textos(data={"motivo": "fora_de_escopo"}) == {"motivo": "fora_de_escopo"}
    assert ocultar_textos(data={"ls_model_name": "qwen2.5:7b"}) == {"ls_model_name": "qwen2.5:7b"}


def test_o_texto_de_um_erro_nao_vai_para_o_trace():
    """O `status_message` fica fora da máscara do SDK."""
    handler = _classe_do_callback()()
    erro = ValueError("não li a mensagem: sou da Acme")
    assert "Acme" not in str(handler._get_error_level_and_status_message(erro))
    handler.ocultar_erros = False
    assert "Acme" in str(handler._get_error_level_and_status_message(erro))
