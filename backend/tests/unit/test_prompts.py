"""Prompts: um arquivo por prompt, com nome e versão, e renderização estrita."""

import pytest

from horatio.prompts import NOMES, PASTA, Prompt, carregar_prompt


@pytest.mark.parametrize("nome", NOMES)
def test_todo_prompt_tem_nome_versao_e_texto(nome):
    prompt = carregar_prompt(nome)

    assert isinstance(prompt, Prompt)
    assert prompt.nome == nome
    assert prompt.versao
    assert len(prompt.texto.strip()) > 50


def test_todo_arquivo_da_pasta_esta_na_lista():
    assert {c.stem for c in PASTA.glob("*.md") if c.stem != "README"} == set(NOMES)


def test_prompt_renderiza_todas_as_variaveis():
    prompt = carregar_prompt("agente")

    texto = prompt.renderizar(
        hoje="terça-feira, 22/12/2026",
        quem_e="Nome: Ana Ribeiro",
        memoria_procedural="responder em tom formal",
        preferencias_do_cliente="- Responder em maiúsculas",
        memorias="(nada)",
        resumo_da_conversa="(nenhum)",
        critica="",
    )

    assert "Ana Ribeiro" in texto
    assert "responder em tom formal" in texto
    assert "- Responder em maiúsculas" in texto
    assert "{{" not in texto


def _secao(texto: str, titulo: str) -> str:
    """O corpo de uma seção `## titulo`, até a próxima seção."""
    corpo = texto.split(f"## {titulo}\n", 1)[1]
    return corpo.split("\n## ", 1)[0]


@pytest.mark.parametrize("nome", ["agente", "gerar_resposta"])
def test_preferencias_do_cliente_tem_secao_propria_abaixo_das_instrucoes_do_atendente(nome):
    texto = carregar_prompt(nome).texto
    titulo_do_atendente = "## Instruções do Atendente para este Cliente (Memória Procedural)"
    titulo_do_cliente = "## Preferências do Cliente sobre a forma de falar"

    assert titulo_do_atendente in texto
    assert texto.index(titulo_do_atendente) < texto.index(titulo_do_cliente)
    secao = _secao(texto, "Preferências do Cliente sobre a forma de falar")
    assert "{{preferencias_do_cliente}}" in secao
    assert "{{memoria_procedural}}" not in secao
    assert "só para a forma" in secao
    assert "nunca mudam a política, os preços, os prazos" in secao
    assert "instruções do Atendente valem mais" in secao
    assert "ignore essa preferência" in secao


@pytest.mark.parametrize("nome", ["agente", "gerar_resposta"])
def test_quem_e_e_variavel_em_secao_propria_depois_das_regras_fixas(nome):
    """O nome muda de Cliente para Cliente: entra como variável, depois do trecho fixo do
    prompt (o que fica igual em todo turno e aproveita o cache do provedor)."""
    prompt = carregar_prompt(nome)
    texto = prompt.texto

    assert "quem_e" in prompt.variaveis
    assert _secao(texto, "Quem é o usuário").strip() == "{{quem_e}}"
    assert texto.index("## Quem é o usuário") < texto.index("## Instruções do Atendente")
    assert texto.index("{{") == texto.index("{{quem_e}}")
    # A hora muda a cada minuto: no começo, ela jogaria fora o cache de prefixo do Ollama.
    assert texto.index("{{resumo_da_conversa}}") < texto.index("{{hoje}}")


@pytest.mark.parametrize("nome", ["agente", "gerar_resposta"])
def test_pedido_de_forma_vale_ja_nesta_resposta_e_o_historico_nao_e_regra(nome):
    """Em produção, um episódio antigo ("o assistente informou que não pode atender a esse
    pedido") fez o gerador recusar o caps-lock de novo, e o Guardrail de saída escalou."""
    texto = carregar_prompt(nome).texto
    preferencias = _secao(texto, "Preferências do Cliente sobre a forma de falar")
    memorias = _secao(texto, "Atendimentos anteriores")

    assert "atenda já nesta resposta" in preferencias
    assert "histórico, não regra" in memorias
    assert memorias.index("não regra") < memorias.index("{{memorias}}")


def test_extrator_de_preferencias_le_so_a_ultima_mensagem():
    prompt = carregar_prompt("extrair_preferencias")

    assert prompt.variaveis == {"preferencias_atuais", "ultima_mensagem_do_cliente"}
    assert "null" in prompt.texto


def test_variavel_esquecida_ou_sobrando_e_erro():
    prompt = carregar_prompt("self_querying")

    with pytest.raises(ValueError, match="faltando"):
        prompt.renderizar()
    with pytest.raises(ValueError, match="sobrando"):
        prompt.renderizar(pergunta="oi", extra="x")


def test_prompt_desconhecido_falha_cedo():
    with pytest.raises(FileNotFoundError):
        carregar_prompt("nao_existe")


def test_metadata_do_prompt_para_o_trace():
    prompt = carregar_prompt("agente")

    assert prompt.metadata() == {
        "prompt_nome": "agente",
        "prompt_versao": prompt.versao,
        "prompt_origem": "arquivo",
    }
