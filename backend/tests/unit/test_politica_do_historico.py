"""O que a Base promete ao Cliente sobre as conversas é o que o sistema faz."""

from horatio.nucleo.config import Config
from horatio.rag.documentos import carregar_documentos
from horatio.rag.ingestao import PASTA_PADRAO


def test_o_prazo_do_documento_e_o_da_configuracao():
    padrao = Config.model_fields["historico_dias"].default
    (documento,) = (
        d
        for d in carregar_documentos(PASTA_PADRAO)
        if d.nome == "atendimento_acesso_e_privacidade.md"
    )
    assert f"{padrao} dias" in documento.texto
