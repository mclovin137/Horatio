"""Configuração única do sistema, lida do ambiente ou de um arquivo .env."""

from functools import cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

Provedor = Literal["ollama", "openai", "groq", "iris"]


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Infraestrutura
    database_url: str = "postgresql://horatio:horatio@localhost:5440/horatio"
    qdrant_url: str = "http://localhost:6333"
    origens_permitidas: list[str] = ["*"]

    # Chaves (ausentes = recurso desligado ou falso)
    openai_api_key: str | None = None
    groq_api_key: str | None = None
    typesafe_api_key: str | None = None
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_base_url: str = "http://localhost:3001"

    # Modelos (ver docs/adr/0002 e 0008): cada papel tem um provedor e um modelo
    modelos_falsos: bool = False
    provedor_gerador: Provedor = "ollama"
    modelo_gerador: str = "qwen2.5:7b"
    provedor_juiz: Provedor = "ollama"
    modelo_juiz: str = "llama3.1:8b"
    provedor_trabalhador: Provedor = "ollama"
    modelo_trabalhador: str = "qwen2.5:7b"
    ollama_url: str = "http://localhost:11434"
    # Íris, o gateway de IA: em `modelo_*` vai o perfil dela (suporte, decisao), não um modelo.
    # Com ela, as chaves dos provedores ficam só na Íris (ver docs/adr/0021).
    iris_url: str = "http://localhost:8088"
    iris_chave: str | None = None
    # O padrão do Ollama corta o começo do prompt, onde ficam as regras, sem avisar.
    ollama_contexto: int = Field(default=8192, ge=4096)
    # Um modelo pequeno às vezes entra em laço e escreve sem parar. Sem estes dois limites, uma
    # conversa só segurou o worker por mais de uma hora.
    ollama_maximo_de_tokens: int = Field(default=1024, ge=128)
    ollama_espera_segundos: float = Field(default=300, gt=0)
    # Quem decide Guardrails e Roteador: o trabalhador (`llm`) ou o Jev, da TypeSafe.
    decisor: Literal["llm", "jev"] = "llm"

    # O Ariel, de onde vêm o login, os embarques e as cotações (ver docs/adr/0017)
    ariel_url: str = "http://localhost:8080"
    # Cifra, no banco, o cookie da sessão de cada usuário no Ariel. Mínimo de 32 caracteres.
    chave_das_sessoes: str = ""

    # RAG (ver docs/adr/0003)
    embedder: Literal["minilm", "openai"] = "minilm"
    chunker: Literal["recursivo", "markdown", "semantico"] = "markdown"
    # O bge é multilíngue e o que mais acerta, mas o mais lento; o ColBERT foi treinado em inglês
    # (docs/avaliacoes/fase-8c-reranker.md).
    reranker: Literal["colbert", "bge", "nenhum"] = "bge"
    # O filtro que um modelo pequeno sugere esconde o documento certo: "prazo de avaria" virava
    # tipo=politica, e o prazo está num procedimento. Vale a pena com uma base bem maior.
    self_querying: bool = False
    minimo_candidatos_filtrados: int = 3
    # Trechos que cada busca (densa e por palavras) entrega para a fusão e o reranker.
    candidatos_da_busca: int = 20
    # Por quanto tempo os trechos de uma pergunta repetida são reaproveitados; 0 desliga.
    cache_da_busca_horas: int = 24

    # Limiares das decisões (ver horatio/regras)
    limiar_guardrail_entrada: float = 0.7
    limiar_dado_sensivel: float = 0.5
    limiar_guardrail_saida: float = 0.7
    # Abaixo disto, o Roteador não tem certeza, e a mensagem vai para o agente, que tem todas as
    # Ações. Só o Jev devolve confiança: com `DECISOR=llm` ela é sempre 1.
    limiar_roteador: float = 0.5

    # Streaming: com false, o Cliente só vê a resposta depois de o Guardrail de saída aprovar.
    # Com true ele a vê sendo escrita, e o front apaga o rascunho se ela for reprovada: uma
    # promessa indevida chegaria a aparecer na tela.
    tokens_antes_do_guardrail: bool = False

    # A aba Bastidores do chat mostra cada passo, inclusive qual guardrail barrou e por quê. É boa
    # para demonstrar e ensina quem quer burlar: com clientes reais, desligue.
    bastidores: bool = True

    # Coleta de evals (ver horatio/conversas): cada resposta deixa sinais sem texto e pode receber
    # a nota do Cliente. As que deram problema ficam na fila de revisão por `revisao_dias`, e o
    # texto revisado é apagado depois do mesmo prazo.
    coleta_de_evals: bool = True
    revisao_dias: int = Field(default=30, ge=1)

    # Prazo do histórico do chat (ver horatio/conversas/historico.py), em dias sem atividade; 0 não
    # apaga. A Conversa que abriu Chamado só é apagada se tiver o prazo dela.
    historico_dias: int = Field(default=180, ge=0)
    historico_com_chamado_dias: int = Field(default=0, ge=0)

    # Memória de Curto Prazo: acima disto, as mensagens antigas viram resumo
    limite_mensagens_resumo: int = 20

    # Login (ver horatio/acesso): o usuário e a senha são os do Ariel.
    sessao_horas: int = 12

    # Segredo que o frontend (BFF) manda em `X-Bff-Segredo` em toda chamada. Com ele, a api
    # recusa com 403 quem não o traz, menos o `GET /health`. Vazio desliga a conferência.
    bff_segredo: str = ""

    # Prompts: com o Langfuse configurado, o texto vem do rótulo `production` dele e o arquivo
    # em horatio/prompts é o fallback (ver docs/adr/0011). False usa sempre o arquivo.
    prompts_do_langfuse: bool = False

    # O que vai para o Langfuse: por padrão só tempos, custos e decisões. Com true, vai também
    # o texto das Conversas, que pode ter dado de cliente.
    langfuse_conteudo: bool = False


@cache
def config() -> Config:
    """Instância única lida do ambiente. Testes constroem `Config(...)` diretamente."""
    return Config()
