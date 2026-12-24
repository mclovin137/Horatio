"""Mascaramento de dado sensível antes de qualquer gravação em memória."""

import pytest

from horatio.guardrails.mascaramento import mascarar


def test_mascara_cartao_com_espacos():
    assert mascarar("meu cartão é 4111 1111 1111 1111 ok") == "meu cartão é [CARTÃO MASCARADO] ok"


def test_mascara_cartao_com_hifens_e_contiguo():
    assert mascarar("4111-1111-1111-1111") == "[CARTÃO MASCARADO]"
    assert mascarar("cartão 4111111111111111") == "cartão [CARTÃO MASCARADO]"


def test_mascara_cartao_de_13_e_19_digitos():
    assert mascarar("4111111111111") == "[CARTÃO MASCARADO]"
    assert mascarar("4111 1111 1111 1111 111") == "[CARTÃO MASCARADO]"


def test_mascara_cpf_formatado_e_contiguo():
    assert mascarar("meu CPF é 123.456.789-09") == "meu CPF é [CPF MASCARADO]"
    assert mascarar("cpf 12345678909 aqui") == "cpf [CPF MASCARADO] aqui"


def test_mascara_senha_com_dois_pontos_igual_e_verbo():
    assert mascarar("minha senha: abc123") == "minha senha: [SENHA MASCARADA]"
    assert mascarar("senha=abc123") == "senha: [SENHA MASCARADA]"
    assert mascarar("a senha é abc123, ok?") == "a senha: [SENHA MASCARADA], ok?"
    assert mascarar("Senha: X1!") == "senha: [SENHA MASCARADA]"


def test_texto_sem_nada_sensivel_volta_igual():
    texto = "Meu pedido 12345 chegou com defeito, quero trocar. Telefone 11 98765-4321."
    assert mascarar(texto) == texto


def test_mascara_varios_dados_no_mesmo_texto():
    texto = "cpf 123.456.789-09, cartão 4111 1111 1111 1111 e senha: seg"
    esperado = "cpf [CPF MASCARADO], cartão [CARTÃO MASCARADO] e senha: [SENHA MASCARADA]"
    assert mascarar(texto) == esperado


def test_mascara_cvv_e_codigo_de_seguranca():
    assert mascarar("meu cvv é 123") == "meu cvv é [CVV MASCARADO]"
    assert mascarar("CVV: 4567 ok") == "CVV: [CVV MASCARADO] ok"
    assert mascarar("código de segurança 987") == "código de segurança [CVV MASCARADO]"


def test_mascarar_duas_vezes_nao_muda_nada():
    texto = "cartão 4111 1111 1111 1111, cvv 123 e senha: abc"
    assert mascarar(mascarar(texto)) == mascarar(texto)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("cpf 123.456.78909", "cpf [CPF MASCARADO]"),
        ("cpf 123 456 789 09 ok", "cpf [CPF MASCARADO] ok"),
        ("4111.1111.1111.1111", "[CARTÃO MASCARADO]"),
        ("4111\u200b1111\u200d1111\u20601111", "[CARTÃO MASCARADO]"),
        ("rg: 4.567.890", "rg: [RG MASCARADO]"),
        ("meu RG é 12.345.678-X", "meu RG é [RG MASCARADO]"),
        ("cnpj 12.345.678/0001-90", "cnpj [CNPJ MASCARADO]"),
        ("sou da 12345678/0001-90.", "sou da [CNPJ MASCARADO]."),
        ("CNPJ: 12345678000190", "CNPJ: [CNPJ MASCARADO]"),
        ("minha senha do sistema é flor2020", "minha senha: [SENHA MASCARADA]"),
        ("senha eh flor2020", "senha: [SENHA MASCARADA]"),
    ],
)
def test_mascara_formas_que_escapavam(texto, esperado):
    assert mascarar(texto) == esperado
    assert mascarar(esperado) == esperado


@pytest.mark.parametrize(
    "texto",
    [
        "onde está a nota 104170?",
        "nota 4170, dia 05/01/2027 às 09:00, 500 kg e R$ 10.000,00",
        "cadê o CT-e " + "3526" * 11,
        "meu telefone é (62) 98888-1234",
        "qual o código da ocorrência 03?",
        "qual o horário da senha para coleta?",
        "o rg serve como documento?",
        "eu e minha família 👨\u200d👩\u200d👧",
    ],
)
def test_nao_mascara_o_que_o_atendimento_precisa_ler(texto):
    assert mascarar(texto) == texto


def test_chave_do_cte_com_espacos_e_juntada_e_nao_vira_cartao():
    chave = "3526" * 11
    com_espacos = " ".join(chave[i : i + 4] for i in range(0, 44, 4))

    assert mascarar(f"rastreia {com_espacos}, por favor") == f"rastreia {chave}, por favor"
