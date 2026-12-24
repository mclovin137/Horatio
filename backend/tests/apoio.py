"""Apoio compartilhado pelos testes do grafo, do executor e de ponta a ponta: um cenário
com modelos falsos, Jev falso, Ariel de mentira, checkpointer e Store em memória."""

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from horatio.acoes.chamado import ResumoDoChamado, StoreDeChamadosEmMemoria
from horatio.ariel.falso import ArielFalso
from horatio.grafo.construtor import Dependencias, construir_grafo
from horatio.memoria.salvar import PreferenciasExtraidas
from horatio.memoria.store import criar_store_em_memoria
from horatio.nucleo.config import Config
from horatio.nucleo.falsos import JevFalso, ModeloFalso
from horatio.nucleo.modelos import FabricaDeModelos
from horatio.observabilidade.langfuse import Observabilidade
from horatio.rag.busca import RetrieverFalso
from horatio.rag.chunkers import Chunk

USUARIO = "ana@cliente.test"
CHUNK_PRAZO = Chunk(
    texto="A cotação vale 7 dias corridos.",
    documento="cotacao_como_funciona.md",
    categoria="cotacao",
    publico="cliente",
    vigencia="2026-01-01",
    tipo="politica",
    indice=0,
)
SEM_PREFERENCIAS = PreferenciasExtraidas()
CHAMADO = ResumoDoChamado(resumo="Cliente quer humano", categoria="outro", prioridade="media")


def tool_call(nome: str, args: dict, id: str = "c1") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": nome, "args": args, "id": id}])


class Cenario:
    """Monta o grafo com falsos e expõe o que os testes precisam inspecionar."""

    def __init__(
        self,
        *,
        gerador: list | None = None,
        trabalhador: list | None = None,
        jev: JevFalso | None = None,
        config: Config | None = None,
        ariel: ArielFalso | None = None,
        papel: str = "CLIENTE",
    ) -> None:
        self.config = config or Config(modelos_falsos=True)
        self.gerador = ModeloFalso(gerador or ["Resposta padrão."])
        self.trabalhador = ModeloFalso(trabalhador or [SEM_PREFERENCIAS])
        self.jev = jev or JevFalso(choices={"intencao": "duvida"})
        self.fabrica = FabricaDeModelos(
            self.config, gerador=self.gerador, trabalhador=self.trabalhador, jev=self.jev
        )
        self.retriever = RetrieverFalso([CHUNK_PRAZO])
        self.ariel = ariel or ArielFalso()
        self.sessoes: list[str] = []
        self.papel = papel
        self.chamados = StoreDeChamadosEmMemoria()
        self.store = criar_store_em_memoria()
        self.turnos = 0
        self.grafo = construir_grafo(
            Dependencias(
                config=self.config,
                fabrica=self.fabrica,
                retriever=self.retriever,
                abrir_ariel=self.abrir_ariel,
                chamados=self.chamados,
                observabilidade=Observabilidade(self.config),
            ),
            checkpointer=InMemorySaver(),
            store=self.store,
        )

    def abrir_ariel(self, sessao_id: str) -> ArielFalso:
        self.sessoes.append(sessao_id)
        return self.ariel

    def invocar_config(self, conversa_id="conversa-1"):
        return {"configurable": {"thread_id": conversa_id, "usuario_id": USUARIO}}

    def turno(self, mensagem: str, *, conversa_id="conversa-1") -> dict:
        self.turnos += 1
        turno = f"m{self.turnos}"
        return self.grafo.invoke(
            {
                "messages": [HumanMessage(mensagem, id=turno)],
                "usuario_id": USUARIO,
                "papel": self.papel,
                "sessao_id": "sessao-1",
                "conversa_id": conversa_id,
                "turno": turno,
            },
            self.invocar_config(conversa_id),
        )


def ultima_resposta(estado: dict) -> str:
    return estado["messages"][-1].content


def composicao_falsa(
    *,
    gerador: list | None = None,
    juiz: list | None = None,
    jev: JevFalso | None = None,
    config: Config | None = None,
):
    """O que a raiz de composição entrega aos evals, com modelos e Jev falsos e o retriever
    falso: o grafo de verdade, o juiz, o gerador e o retriever."""
    config = config or Config(modelos_falsos=True)
    fabrica = FabricaDeModelos(
        config,
        gerador=ModeloFalso(gerador or ["Resposta padrão."]),
        juiz=ModeloFalso(juiz or []),
        jev=jev or JevFalso(choices={"intencao": "duvida"}),
    )
    retriever = RetrieverFalso([CHUNK_PRAZO])
    observabilidade = Observabilidade(config)

    class ComposicaoFalsa:
        def __init__(self) -> None:
            self.observabilidade = observabilidade
            self.retriever = retriever

        def juiz(self):
            return fabrica.juiz()

        def gerador(self):
            return fabrica.gerador()

        def construir_grafo(self, *, abrir_ariel, chamados, checkpointer, store):
            deps = Dependencias(
                config=config,
                fabrica=fabrica,
                retriever=retriever,
                abrir_ariel=abrir_ariel,
                chamados=chamados,
                observabilidade=observabilidade,
            )
            return construir_grafo(deps, checkpointer=checkpointer, store=store)

    return ComposicaoFalsa()
