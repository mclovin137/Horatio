"""Os nós do grafo, na ordem em que uma mensagem os atravessa:

    carregar_memoria → guardrail_entrada → roteador
        → recuperar_contexto → gerar_resposta    (dúvida)
        → agente ⟲                               (transação)
        → escalar                                (quer humano)
    → guardrail_saida → salvar_memoria

`escalar` também recebe a segunda reprovação do Guardrail de saída. Cada nó é um método que lê o
estado e devolve só o que muda; modelos, retriever e stores chegam pelo construtor.
"""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    ToolCall,
    ToolMessage,
)
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph.runtime import Runtime
from langgraph.types import Command
from pydantic import ValidationError

from horatio.acoes.chamado import (
    RESPOSTA_AO_ABRIR_CHAMADO,
    StoreDeChamados,
    abrir_chamado,
)
from horatio.acoes.tools import (
    CHAMADO,
    FORA_DO_AR,
    ContextoDoTurno,
    agora,
    anunciar,
    criar_tools,
    dado_do_ariel,
)
from horatio.ariel.tipos import AbrirAriel, Papel
from horatio.grafo.estado import EstadoDaConversa, inicio_do_turno
from horatio.grafo.sem_consulta import COBRANCA, pede_qual_embarque, so_promete
from horatio.guardrails.entrada import REGRAS as REGRAS_DE_ENTRADA
from horatio.guardrails.entrada import avaliar_entrada
from horatio.guardrails.lastro import conferir
from horatio.guardrails.mascaramento import mascarar
from horatio.guardrails.saida import (
    CRITICA_DA_VAZIA,
    RESPOSTA_ESCALADA,
    RESPOSTA_VAZIA,
    avaliar_saida,
)
from horatio.guardrails.saida import REGRAS as REGRAS_DE_SAIDA
from horatio.memoria.carregar import carregar_memorias
from horatio.memoria.salvar import (
    fala_do_jeito_de_falar,
    salvar_episodio,
    salvar_preferencias,
)
from horatio.memoria.tipos import Memorias, memorias_vazias
from horatio.nucleo.config import Config
from horatio.nucleo.mensagens import (
    anteriores_do_cliente,
    formatar_conversa,
    mensagens_anteriores,
    mensagens_do_turno,
    resultados_das_acoes,
    texto_da_ultima_do_cliente,
    ultima_do_cliente,
    ultima_resposta_do_assistente,
)
from horatio.nucleo.modelos import FabricaDeModelos
from horatio.observabilidade.langfuse import Observabilidade
from horatio.prompts import Prompt, carregar_prompt
from horatio.rag.busca import Retriever, formatar_chunks
from horatio.roteador.pedido_obvio import LISTAR, acao_obvia
from horatio.roteador.roteador import REGRAS as REGRAS_DO_ROTEADOR
from horatio.roteador.roteador import rotear

log = logging.getLogger(__name__)

MAXIMO_DE_CORRECOES = 1
MAXIMO_DE_PASSOS = 4
MAXIMO_DE_FALHAS = 2  # Ações seguidas sem resposta do Ariel, no mesmo turno
MENSAGENS_PARA_O_GUARDRAIL = 3  # anteriores do Cliente, contra o ataque em partes
TURNOS_MANTIDOS_APOS_RESUMO = 2
# Entra no histórico no lugar da mensagem barrada: guardada, a tentativa de manipulação voltaria a
# ser lida pelo gerador em todos os turnos seguintes.
MENSAGEM_BARRADA = "(mensagem barrada pelo Guardrail de entrada: {motivo})"
OFERTA_DE_ATENDENTE = "Se precisar de mais alguma coisa, posso passar para um atendente."
MOTIVOS = {
    "pedido_do_cliente": "Cliente pediu para falar com uma pessoa",
    "guardrail_saida": "Resposta reprovada pelo Guardrail de saída",
    "frustracao": "Cliente insatisfeito com o atendimento",
    "falhas_seguidas": "O Ariel não respondeu às consultas",
}
RESPOSTAS_AO_ESCALAR = {
    "guardrail_saida": RESPOSTA_ESCALADA,
    "frustracao": (
        "Sinto muito por isso. Abri um chamado para um atendente assumir o seu caso. "
        "A resposta chega nesta conversa."
    ),
    "falhas_seguidas": (
        "Não consegui consultar os seus embarques agora. Para você não ficar sem resposta, abri um "
        "chamado, e um atendente responde nesta conversa."
    ),
}
GUARDRAIL_FORA_DO_AR = "guardrail_fora_do_ar"
AVISO_DE_RESPOSTA_REPROVADA = "(resposta reprovada pelo Guardrail de saída, não enviada)"


@dataclass(frozen=True)
class Dependencias:
    config: Config
    fabrica: FabricaDeModelos
    retriever: Retriever
    abrir_ariel: AbrirAriel
    chamados: StoreDeChamados
    observabilidade: Observabilidade


class NosDoGrafo:
    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps
        self.config = deps.config
        self.obs = deps.observabilidade

    # --- 1. memória -----------------------------------------------------------------------

    def carregar_memoria(self, estado: EstadoDaConversa, runtime: Runtime) -> dict:
        """Zera os campos do turno e lê a memória de quem está na sessão."""
        return {
            **inicio_do_turno(),
            "memorias": carregar_memorias(
                runtime.store,
                estado["usuario_id"],
                conversa_atual=estado.get("conversa_id") or "",
            ),
        }

    # --- 2. Guardrail de entrada ----------------------------------------------------------

    def guardrail_entrada(self, estado: EstadoDaConversa) -> dict:
        original = ultima_do_cliente(estado["messages"])
        texto = mascarar(str(original.content))
        resultado = avaliar_entrada(
            self.deps.fabrica.jev(),
            texto,
            limiar=self.config.limiar_guardrail_entrada,
            limiar_sensivel=self.config.limiar_dado_sensivel,
            ultima_resposta=ultima_resposta_do_assistente(estado["messages"]),
            anteriores=anteriores_do_cliente(
                estado["messages"], quantas=MENSAGENS_PARA_O_GUARDRAIL
            ),
        )
        self.obs.registrar_jev(
            "guardrail_entrada",
            {"mensagem": texto},
            resultado.respostas,
            metadata={
                **REGRAS_DE_ENTRADA.metadata(),
                "limiar": self.config.limiar_guardrail_entrada,
                "bloqueio": resultado.bloqueio,
            },
        )
        foi_mascarada = texto != original.content
        mensagens: list[BaseMessage] = []
        if resultado.bloqueio:
            barrada = MENSAGEM_BARRADA.format(motivo=resultado.bloqueio)
            mensagens.append(HumanMessage(barrada, id=original.id))
        elif foi_mascarada:
            mensagens.append(HumanMessage(texto, id=original.id))
        if resultado.resposta_fixa:
            mensagens.append(AIMessage(resultado.resposta_fixa))
        return {
            "mensagem_sensivel": resultado.sensivel or foi_mascarada,
            "bloqueio": resultado.bloqueio,
            **({"desfecho": "Resolvida"} if resultado.bloqueio else {}),
            **({"escalada_por": "frustracao"} if resultado.escalar else {}),
            **({"messages": mensagens} if mensagens else {}),
        }

    # --- 3. Roteador ----------------------------------------------------------------------

    def roteador(self, estado: EstadoDaConversa) -> dict:
        mensagem = texto_da_ultima_do_cliente(estado["messages"])
        roteamento = rotear(
            self.deps.fabrica.jev(),
            mensagem,
            episodios=estado["memorias"]["episodica"],
            ultima_resposta=ultima_resposta_do_assistente(estado["messages"]),
        )
        self.obs.registrar_jev(
            "roteador",
            {"mensagem": mensagem},
            roteamento.respostas,
            metadata={**REGRAS_DO_ROTEADOR.metadata(), "intencao": roteamento.intencao},
        )
        # Na dúvida entre os caminhos, vale o agente: ele tem todas as Ações, inclusive a busca.
        incerto = roteamento.confianca < self.config.limiar_roteador
        intencao = "transacao" if incerto else roteamento.intencao
        return {"intencao": intencao}

    # --- 4a. caminho da dúvida -------------------------------------------------------------

    def recuperar_contexto(self, estado: EstadoDaConversa) -> dict:
        pergunta = texto_da_ultima_do_cliente(estado["messages"])
        anunciar("consultar_base_de_conhecimento", {"pergunta": pergunta})
        chunks = self.deps.retriever.buscar(pergunta, k=5, publico="cliente")
        return {
            "contexto": [chunk.model_dump() for chunk in chunks],
            "acoes_tomadas": ["consultar_base_de_conhecimento"],
        }

    def gerar_resposta(self, estado: EstadoDaConversa) -> dict:
        prompt = carregar_prompt("gerar_resposta")
        sistema = self._prompt_de_sistema(
            prompt, estado, contexto=formatar_chunks(estado["contexto"])
        )
        resposta = self.deps.fabrica.gerador().invoke(
            [sistema, *estado["messages"]], config={"metadata": prompt.metadata()}
        )
        return {"resposta_candidata": str(resposta.content)}

    # --- 4b. caminho da transação ----------------------------------------------------------

    def agente(
        self, estado: EstadoDaConversa
    ) -> Command[Literal["agente", "guardrail_saida", "escalar"]]:
        """Um passo do loop: ou o modelo pede Ações, ou as Ações pedidas rodam. Depois de
        `MAXIMO_DE_PASSOS` pedidos no turno, ele precisa responder com o que já tem. Quando a
        mensagem já traz o embarque, a primeira Ação sai do código, sem gastar o modelo."""
        ultima = estado["messages"][-1]
        if isinstance(ultima, AIMessage) and ultima.tool_calls:
            return self._executar_acoes(estado, ultima.tool_calls)

        prompt = carregar_prompt("agente")
        gerador = self.deps.fabrica.gerador()
        pedidos = sum(
            isinstance(m, AIMessage) and bool(m.tool_calls)
            for m in mensagens_do_turno(estado["messages"])
        )
        if not pedidos and (obvia := acao_obvia(texto_da_ultima_do_cliente(estado["messages"]))):
            return self._pedir(*obvia)
        modelo = gerador if pedidos >= MAXIMO_DE_PASSOS else gerador.bind_tools(self._tools(estado))
        entrada = [self._prompt_de_sistema(prompt, estado), *estado["messages"]]
        config: RunnableConfig = {"metadata": prompt.metadata()}
        resposta = modelo.invoke(entrada, config=config)
        if not pedidos and not resposta.tool_calls and so_promete(str(resposta.content)):
            # Uma segunda chance, fora do histórico. Se ele insistir em perguntar qual é o
            # embarque, a lista responde: é leitura, e só dos embarques da própria sessão.
            cobranca = [AIMessage(str(resposta.content)), HumanMessage(COBRANCA)]
            resposta = modelo.invoke([*entrada, *cobranca], config=config)
            if not resposta.tool_calls and pede_qual_embarque(str(resposta.content)):
                return self._pedir(LISTAR, {})
        if resposta.tool_calls:
            return Command(goto="agente", update={"messages": [resposta]})
        return Command(goto="guardrail_saida", update={"resposta_candidata": str(resposta.content)})

    @staticmethod
    def _pedir(nome: str, args: dict[str, Any]) -> Command[Literal["agente"]]:
        """Um pedido de Ação que sai do código, no mesmo formato do que sai do modelo."""
        chamada = {"name": nome, "args": args, "id": f"obvia-{uuid.uuid4().hex}"}
        pedido = AIMessage(content="", tool_calls=[chamada])
        return Command(goto="agente", update={"messages": [pedido]})

    def _executar_acoes(
        self, estado: EstadoDaConversa, chamadas: Sequence[ToolCall]
    ) -> Command[Literal["agente", "escalar"]]:
        tools = {tool.name: tool for tool in self._tools(estado)}
        resultados = [
            ToolMessage(
                content=self._executar(tools, c["name"], c["args"]),
                tool_call_id=c["id"],
                name=c["name"],
            )
            for c in chamadas
        ]
        nomes = [c["name"] for c in chamadas]
        turno = [*mensagens_do_turno(estado["messages"]), *resultados]
        falhou = falhas_seguidas(turno) >= MAXIMO_DE_FALHAS
        return Command(
            goto="escalar" if falhou else "agente",
            update={
                **({"escalada_por": "falhas_seguidas"} if falhou else {}),
                "messages": resultados,
                "acoes_tomadas": [*estado.get("acoes_tomadas", []), *nomes],
                **({"desfecho": "Escalada"} if CHAMADO in nomes else {}),
            },
        )

    @staticmethod
    def _executar(tools: dict[str, BaseTool], nome: str, args: dict[str, Any]) -> str:
        if nome not in tools:
            return f"A Ação {nome} não existe."
        try:
            return str(tools[nome].invoke(args))
        except ValidationError as exc:
            # Um modelo pequeno erra o tipo ou esquece um campo: com o motivo, ele corrige.
            campos = ", ".join(str(e["loc"][0]) for e in exc.errors() if e["loc"])
            return f"Não foi possível: confira {campos or 'os dados'} e pergunte o que faltar."

    def _tools(self, estado: EstadoDaConversa) -> list[BaseTool]:
        turno = ContextoDoTurno(
            usuario_id=estado["usuario_id"],
            papel=estado.get("papel", "CLIENTE"),
            sessao_id=estado.get("sessao_id", ""),
            conversa_id=estado.get("conversa_id", ""),
            messages=list(estado["messages"]),
        )
        return criar_tools(
            turno,
            abrir_ariel=self.deps.abrir_ariel,
            chamados=self.deps.chamados,
            retriever=self.deps.retriever,
            trabalhador=self.deps.fabrica.trabalhador(),
        )

    # --- 5. Guardrail de saída -------------------------------------------------------------

    def guardrail_saida(
        self, estado: EstadoDaConversa
    ) -> Command[Literal["salvar_memoria", "gerar_resposta", "agente", "escalar"]]:
        candidata = estado.get("resposta_candidata") or ""
        if not candidata.strip():
            return self._reprovar(estado, RESPOSTA_VAZIA, CRITICA_DA_VAZIA)
        trechos = [formatar_chunks([chunk]) for chunk in estado.get("contexto", [])]
        acoes = resultados_das_acoes(estado["messages"])
        # O que o Cliente e o chatbot já disseram também é fonte: repetir não é inventar.
        ditas = [str(m.content) for m in mensagens_anteriores(estado["messages"])]
        fontes = [*trechos, *acoes, *ditas, estado.get("resumo") or "", agora()]
        if falha := conferir(candidata, fontes):
            return self._reprovar(estado, *falha)
        try:
            resultado = avaliar_saida(
                self.deps.fabrica.jev(),
                candidata,
                pergunta=texto_da_ultima_do_cliente(estado["messages"]),
                trechos=trechos,
                resultados_das_acoes=acoes,
                cliente_atual=descrever_usuario(estado.get("papel", "CLIENTE")),
                ultima_resposta=ultima_resposta_do_assistente(
                    mensagens_anteriores(estado["messages"])
                ),
                limiar=self.config.limiar_guardrail_saida,
            )
        except Exception:  # noqa: BLE001 - sem julgamento, a resposta não sai
            log.exception("guardrail de saída falhou; a conversa vai para um atendente")
            return self._desistir(GUARDRAIL_FORA_DO_AR)
        self.obs.registrar_jev(
            "guardrail_saida",
            {"resposta": candidata},
            resultado.respostas,
            metadata={
                **REGRAS_DE_SAIDA.metadata(),
                "limiar": self.config.limiar_guardrail_saida,
                "motivo": resultado.motivo,
            },
        )
        if resultado.aprovada:
            return Command(
                goto="salvar_memoria",
                update={
                    "messages": [AIMessage(candidata)],
                    "desfecho": estado.get("desfecho") or "Resolvida",
                },
            )
        return self._reprovar(estado, resultado.motivo, resultado.critica)

    def _reprovar(
        self, estado: EstadoDaConversa, motivo: str | None, critica: str | None
    ) -> Command[Literal["gerar_resposta", "agente", "escalar", "salvar_memoria"]]:
        """Na primeira vez, volta para quem escreveu, com a crítica. Na segunda, se uma Ação trouxe
        o dado, o Cliente recebe o próprio dado, sem texto do modelo; senão, vai a um Atendente."""
        tentativas = estado.get("tentativas", 0)
        if tentativas < MAXIMO_DE_CORRECOES:
            return Command(
                goto="gerar_resposta" if estado.get("intencao") == "duvida" else "agente",
                update={
                    "critica": critica,
                    "motivo_da_reprovacao": motivo,
                    "tentativas": tentativas + 1,
                },
            )
        do_turno = mensagens_do_turno(estado["messages"])
        if dado := dado_do_ariel([str(m.content) for m in do_turno if isinstance(m, ToolMessage)]):
            return Command(
                goto="salvar_memoria",
                update={
                    "messages": [AIMessage(f"{dado}\n\n{OFERTA_DE_ATENDENTE}")],
                    "motivo_da_reprovacao": motivo,
                    "desfecho": estado.get("desfecho") or "Resolvida",
                },
            )
        return self._desistir(motivo)

    def _desistir(self, motivo: str | None) -> Command[Literal["escalar"]]:
        return Command(
            goto="escalar",
            update={"escalada_por": "guardrail_saida", "motivo_da_reprovacao": motivo},
        )

    # --- desvio: escalar para um Atendente -------------------------------------------------

    def escalar(self, estado: EstadoDaConversa) -> dict:
        """Abre um Chamado e responde com texto fixo, sem passar pelo modelo."""
        por = estado.get("escalada_por") or "pedido_do_cliente"
        conversa = list(estado["messages"])
        if por == "guardrail_saida":
            reprovada = estado.get("resposta_candidata") or ""
            conversa.append(AIMessage(f"{AVISO_DE_RESPOSTA_REPROVADA} {reprovada}"))
        causa = estado.get("motivo_da_reprovacao")
        anunciar(CHAMADO, {"motivo": f"{MOTIVOS[por]} ({causa})" if causa else MOTIVOS[por]})
        abrir_chamado(
            self.deps.fabrica.trabalhador(),
            self.deps.chamados,
            conversa_id=estado.get("conversa_id", ""),
            usuario_id=estado["usuario_id"],
            messages=conversa,
        )
        resposta = RESPOSTAS_AO_ESCALAR.get(por, RESPOSTA_AO_ABRIR_CHAMADO)
        return {
            "messages": [AIMessage(resposta)],
            "desfecho": "Escalada",
            "escalada_por": por,
            "acoes_tomadas": [*estado.get("acoes_tomadas", []), "abrir_chamado"],
        }

    # --- 6. memória de longo prazo e resumo --------------------------------------------------

    def salvar_memoria(self, estado: EstadoDaConversa, runtime: Runtime) -> dict:
        """O episódio leva apenas Ações e desfecho; a preferência não é procurada em turno com dado
        sensível, nem em turno barrado pelo Guardrail de entrada, porque ela entra no prompt de
        sistema das próximas Conversas."""
        usuario = estado["usuario_id"]
        salvar_episodio(
            runtime.store,
            usuario,
            conversa_id=estado.get("conversa_id") or "",
            desfecho=estado.get("desfecho") or "Resolvida",
            acoes=list(estado.get("acoes_tomadas", [])),
        )
        ultima = texto_da_ultima_do_cliente(estado["messages"])
        pulou = estado.get("mensagem_sensivel") or estado.get("bloqueio")
        if not pulou and fala_do_jeito_de_falar(ultima):
            salvar_preferencias(
                runtime.store,
                self.deps.fabrica.trabalhador(),
                usuario,
                list(estado["messages"]),
                atuais=list(estado["memorias"]["preferencias"]),
            )
        return self._resumir_se_longa(estado)

    def _resumir_se_longa(self, estado: EstadoDaConversa) -> dict:
        """Acima do limite, tudo antes dos últimos turnos vira um resumo. O corte é sempre
        numa mensagem do Cliente, para nunca separar um pedido de Ação do seu resultado."""
        mensagens = estado["messages"]
        if len(mensagens) <= self.config.limite_mensagens_resumo:
            return {}
        do_cliente = [i for i, m in enumerate(mensagens) if isinstance(m, HumanMessage)]
        if len(do_cliente) <= TURNOS_MANTIDOS_APOS_RESUMO:
            return {}
        corte = do_cliente[-TURNOS_MANTIDOS_APOS_RESUMO]
        antigas = mensagens[:corte]
        prompt = carregar_prompt("resumir_conversa")
        resumo = self.deps.fabrica.trabalhador().invoke(
            [
                SystemMessage(
                    prompt.renderizar(
                        resumo_anterior=estado.get("resumo") or "(nenhum)",
                        mensagens=formatar_conversa(antigas, com_acoes=True),
                    )
                ),
                HumanMessage("Resuma."),
            ],
            config={"metadata": prompt.metadata()},
        )
        return {
            "resumo": str(resumo.content),
            "messages": [RemoveMessage(id=m.id) for m in antigas if m.id],
        }

    # --- prompt de sistema comum ao gerador e ao agente ------------------------------------

    def _prompt_de_sistema(
        self, prompt: Prompt, estado: EstadoDaConversa, **extras: str
    ) -> SystemMessage:
        memorias = estado.get("memorias") or memorias_vazias()
        return SystemMessage(
            prompt.renderizar(
                hoje=agora(),
                quem_e=descrever_usuario(estado.get("papel", "CLIENTE")),
                memoria_procedural=memorias["procedural"] or "(nenhuma)",
                preferencias_do_cliente=formatar_preferencias(memorias["preferencias"]),
                memorias=formatar_memorias(memorias),
                resumo_da_conversa=estado.get("resumo") or "(nenhum)",
                critica=formatar_critica(estado),
                **extras,
            )
        )


def falhas_seguidas(mensagens: Sequence[BaseMessage]) -> int:
    """Quantas das últimas Ações, sem nenhuma que deu certo depois, não tiveram resposta."""
    resultados = [str(m.content) for m in mensagens if isinstance(m, ToolMessage)]
    seguidas = 0
    for resultado in reversed(resultados):
        if resultado != FORA_DO_AR:
            break
        seguidas += 1
    return seguidas


def descrever_usuario(papel: Papel) -> str:
    """Sem e-mail nem empresa: o modelo não precisa deles para responder."""
    if papel == "OPERADOR":
        return "Operador da equipe, que enxerga os embarques de todos os clientes."
    return "Cliente que contrata fretes. As Ações só alcançam os embarques da empresa dele."


def formatar_preferencias(preferencias: list[str]) -> str:
    """Uma linha por preferência; a normalização já garantiu que nenhuma quebra a linha."""
    return "\n".join(f"- {preferencia}" for preferencia in preferencias) or "(nenhuma)"


def formatar_memorias(memorias: Memorias) -> str:
    return (
        "\n".join(
            f"- {e['data'][:10]}: {', '.join(e['acoes']) or 'nenhuma Ação'} ({e['desfecho']})"
            for e in memorias["episodica"]
        )
        or "(nada registrado)"
    )


def formatar_critica(estado: EstadoDaConversa) -> str:
    critica = estado.get("critica")
    if not critica:
        return ""
    return (
        "## ATENÇÃO: sua resposta anterior foi reprovada pelo Guardrail de saída\n"
        f"Resposta reprovada: {estado.get('resposta_candidata') or ''}\n"
        f"Crítica: {critica}\n"
        "Escreva uma nova resposta corrigindo exatamente esse ponto."
    )
