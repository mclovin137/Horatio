"""Langfuse: cada Conversa é uma sessão, cada chamada ao Jev é um span com probabilidades,
e os prompts vêm do Prompt Management dele, com o arquivo do código como fallback.

Sem chaves configuradas, tudo aqui é no-op, para o sistema (e os testes) rodarem sem Langfuse.
"""

import hashlib
import logging
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from functools import cache
from typing import Any

from horatio.nucleo.config import Config
from horatio.nucleo.jev import EstadoDoJev, RespostasJev
from horatio.prompts import Prompt, usar_fonte

log = logging.getLogger(__name__)


OCULTO = "[oculto]"
# Metadados escritos pelo próprio sistema: nomes e versões, nunca o que o Cliente escreveu.
CHAVES_VISIVEIS = frozenset(
    {
        *("prompt_nome", "prompt_versao", "prompt_origem", "regras_nome", "bloqueio", "motivo"),
        *("intencao", "tipo", "fonte", "langgraph_node", "ls_provider", "ls_model_name"),
    }
)


# Um nome do sistema, como `fora_de_escopo` ou `qwen2.5:7b`. O modelo também escreve em chaves com
# estes nomes (o `motivo` de um chamado), e aí o valor é uma frase.
_NOME = re.compile(r"(?=[^\d]*[A-Za-z])(?!.*\d{5})[A-Za-z0-9_.:/-]{1,60}")


def ocultar_textos(*, data: Any, **_: Any) -> Any:
    """Troca todo texto por `[oculto]`, a não ser o das chaves conhecidas. Números ficam: são
    probabilidades, contagens e limiares. Na dúvida, oculta: o Langfuse é um terceiro, e a
    Conversa pode ter dado de cliente."""
    if data is None or isinstance(data, bool | int | float):
        return data
    if isinstance(data, dict):
        return {
            chave: valor
            if chave in CHAVES_VISIVEIS
            and isinstance(valor, str)
            and (chave == "prompt_versao" or _NOME.fullmatch(valor))
            else ocultar_textos(data=valor)
            for chave, valor in data.items()
        }
    if isinstance(data, list | tuple):
        return [ocultar_textos(data=item) for item in data]
    return OCULTO


class Observabilidade:
    def __init__(self, config: Config, *, cliente: Any | None = None) -> None:
        self.config = config
        self._cliente = cliente
        if cliente is None and config.langfuse_public_key and config.langfuse_secret_key:
            from langfuse import Langfuse

            self._cliente = Langfuse(
                public_key=config.langfuse_public_key,
                secret_key=config.langfuse_secret_key,
                base_url=config.langfuse_base_url,
                mask=None if config.langfuse_conteudo else ocultar_textos,
            )
            if config.prompts_do_langfuse:
                usar_fonte(PromptsDoLangfuse(self._cliente))

    @property
    def ativa(self) -> bool:
        return self._cliente is not None

    @property
    def cliente(self) -> Any | None:
        """O cliente do Langfuse (datasets e runs dos evals), ou None sem chaves."""
        return self._cliente

    def callback(self) -> Any | None:
        """CallbackHandler do LangChain, para passar no invoke do grafo, que liga cada geração
        à versão do prompt do Langfuse que veio na metadata da chamada."""
        if not self.ativa:
            return None
        callback = _classe_do_callback()()
        callback.ocultar_erros = not self.config.langfuse_conteudo
        return callback

    @contextmanager
    def contexto_da_conversa(
        self,
        conversa_id: str,
        usuario_id: str,
        *,
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Iterator[None]:
        """session_id = a Conversa, user_id = um apelido do usuário, em todos os spans dentro."""
        if not self.ativa:
            yield
            return
        from langfuse import propagate_attributes

        with propagate_attributes(
            session_id=conversa_id, user_id=_apelido(usuario_id), tags=tags, metadata=metadata
        ):
            yield

    def registrar_jev(
        self,
        nome: str,
        estado: EstadoDoJev,
        respostas: RespostasJev,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Span manual por chamada ao Jev, com as probabilidades e a confiança como metadata."""
        if not self.ativa:
            return
        meta = {
            "probabilidades": respostas.probabilidades(),
            "confianca": {n: r.confianca for n, r in respostas.choices.items()},
            **(metadata or {}),
        }
        saida = {
            **{n: r.probabilidade for n, r in respostas.nouls.items()},
            **{n: r.escolha for n, r in respostas.choices.items()},
        }
        with self._cliente.start_as_current_observation(
            name=f"jev.{nome}", as_type="guardrail", input=estado, output=saida, metadata=meta
        ):
            pass

    def marcar(self, *, tags: list[str] | None = None, metadata: dict[str, Any] | None = None):
        """Tags do trace (intenção do Roteador, motivo de bloqueio) e metadata (prompt)."""
        if not self.ativa:
            return nullcontext()
        from langfuse import propagate_attributes

        return propagate_attributes(tags=tags, metadata=metadata)

    def encerrar(self) -> None:
        if self.ativa and hasattr(self._cliente, "flush"):
            self._cliente.flush()


def _apelido(usuario_id: str) -> str:
    """O mesmo usuário tem sempre o mesmo apelido, e o e-mail não sai daqui."""
    return hashlib.sha256(usuario_id.encode()).hexdigest()[:12]


class PromptsDoLangfuse:
    """Fonte dos prompts: o rótulo `production` no Langfuse, com o arquivo como fallback.

    O SDK guarda cada prompt em cache e o renova em segundo plano, então só a primeira busca
    espera a rede. Se a busca de um prompt falhar, a fonte usa o arquivo e só tenta aquele
    prompt de novo depois de `pausa_s`, para uma queda do Langfuse não atrasar cada mensagem
    do chat. Um prompt editado no Langfuse que perdeu ou ganhou uma `{{variavel}}` é recusado,
    porque `renderizar` quebraria.
    """

    def __init__(
        self,
        cliente: Any,
        *,
        rotulo: str = "production",
        cache_s: int = 60,
        timeout_s: int = 2,
        pausa_s: float = 60.0,
    ) -> None:
        self._cliente = cliente
        self.rotulo = rotulo
        self.cache_s = cache_s
        self.timeout_s = timeout_s
        self.pausa_s = pausa_s
        self._pausas: dict[str, float] = {}

    def __call__(self, local: Prompt) -> Prompt:
        if time.monotonic() < self._pausas.get(local.nome, 0.0):
            return local
        try:
            remoto = self._cliente.get_prompt(
                local.nome,
                label=self.rotulo,
                type="text",
                fallback=local.texto,
                cache_ttl_seconds=self.cache_s,
                max_retries=0,
                fetch_timeout_seconds=self.timeout_s,
            )
        except Exception as erro:
            return self._pausar(local, f"erro do Langfuse: {erro}")
        if getattr(remoto, "is_fallback", False):
            return self._pausar(local, "Langfuse fora do ar ou prompt inexistente")
        candidato = Prompt(
            nome=local.nome,
            versao=f"langfuse-v{remoto.version}",
            texto=str(remoto.prompt).strip(),
            origem="langfuse",
            referencia=remoto,
        )
        if candidato.variaveis != local.variaveis:
            log.warning(
                "Prompt %s v%s no Langfuse tem variáveis %s, o código espera %s: usando o arquivo",
                local.nome,
                remoto.version,
                sorted(candidato.variaveis),
                sorted(local.variaveis),
            )
            return local
        return candidato

    def _pausar(self, local: Prompt, motivo: str) -> Prompt:
        self._pausas[local.nome] = time.monotonic() + self.pausa_s
        log.warning("Prompt %s: %s; usando o arquivo por %.0f s", local.nome, motivo, self.pausa_s)
        return local


@cache
def _classe_do_callback() -> type:
    """O CallbackHandler oficial só liga uma geração ao prompt registrado numa etapa acima
    dela, como um template do LangChain. Aqui o prompt é renderizado pelo próprio código e
    chega na metadata da chamada ao modelo, então a subclasse o registra no pai da chamada
    antes de o handler procurar por ele."""
    from langfuse.langchain import CallbackHandler

    class CallbackComPrompt(CallbackHandler):
        ocultar_erros = True

        # A máscara do SDK não alcança o `status_message`, e um erro pode citar a Conversa.
        def _get_error_level_and_status_message(self, error):
            nivel, texto = super()._get_error_level_and_status_message(error)
            return nivel, type(error).__name__ if self.ocultar_erros else texto

        def on_tool_end(self, output, **kwargs):
            if self.ocultar_erros and getattr(output, "status", None) == "error":
                output = output.model_copy(update={"content": OCULTO})
            return super().on_tool_end(output, **kwargs)

        def _registrar_prompt(self, parent_run_id: Any, metadata: dict | None) -> None:
            prompt = (metadata or {}).get("langfuse_prompt")
            if prompt is not None and parent_run_id is not None:
                self._prompt_to_parent_run_map[parent_run_id] = prompt

        def on_chat_model_start(
            self, serialized, messages, *, run_id, parent_run_id=None, metadata=None, **kwargs
        ):
            self._registrar_prompt(parent_run_id, metadata)
            return super().on_chat_model_start(
                serialized,
                messages,
                run_id=run_id,
                parent_run_id=parent_run_id,
                metadata=metadata,
                **kwargs,
            )

        def on_llm_start(
            self, serialized, prompts, *, run_id, parent_run_id=None, metadata=None, **kwargs
        ):
            self._registrar_prompt(parent_run_id, metadata)
            return super().on_llm_start(
                serialized,
                prompts,
                run_id=run_id,
                parent_run_id=parent_run_id,
                metadata=metadata,
                **kwargs,
            )

    return CallbackComPrompt
