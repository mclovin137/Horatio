"""O que sobra de um turno para as próximas Conversas do Cliente.

O episódio é montado por código, só com as Ações e o desfecho, e não por um modelo que lê a
Conversa: assim um relato de saúde não tem por onde entrar na memória. O trabalhador só é
chamado para as preferências sobre a forma de falar, e nunca em turno com dado sensível.

O episódio é um por Conversa: cada turno reescreve o mesmo registro, somando as Ações."""

import re
from datetime import UTC, datetime

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langgraph.store.base import BaseStore
from pydantic import BaseModel

from horatio.memoria.procedural import escrever_preferencias
from horatio.memoria.store import namespace_episodica
from horatio.nucleo.mensagens import texto_da_ultima_do_cliente
from horatio.prompts import carregar_prompt


class PreferenciasExtraidas(BaseModel):
    # None quer dizer "não mexer"; uma lista, mesmo vazia, substitui a anterior.
    preferencias: list[str] | None = None


_JEITO_DE_FALAR = re.compile(
    r"\b(?:me chame|me chama|chamar de|respond[ae]|responder|fal[ae]|falar|escrev[ae]|escrever|"
    r"formal|informal|curt[ao]s?|resumid[ao]|detalhad[ao]|emojis?|mai[úu]sculas?|caps|idioma|"
    r"ingl[êe]s|espanhol|portugu[êe]s|tom|senhora?|voc[êe])\b",
    re.IGNORECASE,
)


def fala_do_jeito_de_falar(mensagem: str) -> bool:
    """Se vale a pena chamar o extrator. Num modelo local, uma chamada a mais por turno custa
    segundos, e quase nenhuma mensagem fala disso."""
    return bool(_JEITO_DE_FALAR.search(mensagem))


def salvar_episodio(
    store: BaseStore, usuario_id: str, *, conversa_id: str, desfecho: str, acoes: list[str]
) -> None:
    episodica = namespace_episodica(usuario_id)
    anterior = store.get(episodica, conversa_id)
    todas = [*(anterior.value.get("acoes", []) if anterior else []), *acoes]
    store.put(
        episodica,
        conversa_id,
        {
            "acoes": list(dict.fromkeys(todas)),
            "desfecho": desfecho,
            "data": datetime.now(UTC).isoformat(),
        },
        index=False,
    )


def salvar_preferencias(
    store: BaseStore,
    trabalhador: BaseChatModel,
    usuario_id: str,
    messages: list[BaseMessage],
    *,
    atuais: list[str],
) -> None:
    """O extrator lê só a última mensagem, que é onde o pedido sobre a forma de falar está."""
    prompt = carregar_prompt("extrair_preferencias")
    sistema = prompt.renderizar(
        preferencias_atuais="\n".join(f"- {p}" for p in atuais) or "(nenhuma)",
        ultima_mensagem_do_cliente=texto_da_ultima_do_cliente(messages) or "(nenhuma)",
    )
    extraidas: PreferenciasExtraidas = trabalhador.with_structured_output(
        PreferenciasExtraidas
    ).invoke(
        [SystemMessage(sistema), HumanMessage("Extraia as preferências.")],
        config={"metadata": prompt.metadata()},
    )
    if extraidas.preferencias is not None:
        escrever_preferencias(store, usuario_id, extraidas.preferencias)
