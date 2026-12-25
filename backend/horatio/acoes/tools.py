"""As Ações como tools do LangChain, criadas a cada passo com a Conversa e o usuário fixos.

O modelo só escolhe a Ação e os argumentos. Quem é o usuário vem da sessão, nunca de um
argumento, e o Ariel é consultado com a sessão dele: embarque de outro cliente responde igual a
embarque que não existe.

Nenhuma tool levanta exceção por regra de negócio ou por falha do Ariel: a recusa volta como
texto, com o motivo, para o modelo explicar. Cada Ação é anunciada no stream como `tool_call`."""

import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage
from langchain_core.tools import BaseTool, tool
from langgraph.config import get_stream_writer
from pydantic import Field

from horatio.acoes.chamado import StoreDeChamados, abrir_chamado
from horatio.acoes.dados_da_cotacao import o_que_faltou_dizer
from horatio.ariel.tipos import (
    AbrirAriel,
    Ariel,
    ArielForaDoAr,
    ArielRecusou,
    Cotacao,
    Embarque,
    Ocorrencia,
    Papel,
    PedidoDeCotacao,
    Rastreio,
    SessaoDoArielVencida,
    Uf,
)
from horatio.guardrails.lastro import sem_links
from horatio.rag.busca import Retriever, formatar_chunks

log = logging.getLogger(__name__)

FUSO = ZoneInfo("America/Sao_Paulo")
VALIDADE_DA_COTACAO = timedelta(days=7)  # a do Ariel (docs/adr/002 de lá)
RASTREAR = "rastrear_embarque"
LISTAR = "listar_embarques"
COTAR = "cotar_frete"
CHAMADO = "abrir_chamado"
BASE = "consultar_base_de_conhecimento"
NOMES_DAS_ACOES = (BASE, RASTREAR, LISTAR, COTAR, CHAMADO)
MAXIMO_DE_OPCOES = 3
MAXIMO_DE_OCORRENCIAS = 8
SEM_SESSAO = (
    "Não foi possível consultar: o acesso ao Ariel venceu. Peça ao Cliente para sair e entrar "
    "de novo no Horatio."
)
FORA_DO_AR = (
    "Não foi possível consultar: o sistema de embarques não respondeu. Não invente o resultado. "
    "Sugira tentar de novo em alguns minutos ou ofereça abrir um Chamado."
)
NAO_ENCONTRADO = (
    "Nenhum embarque encontrado para este Cliente com esse número. Peça para conferir a chave do "
    "CT-e (44 dígitos) ou o número da nota fiscal."
)
ESTADOS = {
    "CRIADO": "contratado, aguardando a emissão do CT-e",
    "CTE_AUTORIZADO": "CT-e autorizado, aguardando a coleta",
    "COLETADO": "coletado",
    "EM_TRANSITO": "em trânsito",
    "SAIU_PARA_ENTREGA": "saiu para entrega",
    "ENTREGUE": "entregue",
    "DEVOLVIDO": "devolvido ao remetente",
    "CANCELADO": "cancelado",
}


@dataclass(frozen=True)
class ContextoDoTurno:
    """O que as Ações precisam saber sobre o turno em andamento."""

    usuario_id: str
    papel: Papel
    sessao_id: str
    conversa_id: str
    messages: list[BaseMessage]


def anunciar(nome: str, args: dict[str, Any]) -> None:
    """Registra a Ação no stream (evento `tool_call`); fora de um grafo, não faz nada."""
    try:
        escrever = get_stream_writer()
    except (RuntimeError, KeyError):
        return
    escrever({"tipo": "tool_call", "nome": nome, "args": args})


def criar_tools(
    turno: ContextoDoTurno,
    *,
    abrir_ariel: AbrirAriel,
    chamados: StoreDeChamados,
    retriever: Retriever,
    trabalhador: BaseChatModel,
) -> list[BaseTool]:
    def no_ariel(consulta: Callable[[Ariel], str]) -> str:
        try:
            return consulta(abrir_ariel(turno.sessao_id))
        except SessaoDoArielVencida:
            return SEM_SESSAO
        except ArielRecusou as exc:
            return f"Não foi possível: {exc}."
        except ArielForaDoAr:
            log.warning("o Ariel não respondeu", exc_info=True)
            return FORA_DO_AR

    @tool(BASE)
    def consultar_base_de_conhecimento(pergunta: str) -> str:
        """Busca nas políticas: prazos, cotação, coleta, avaria, atraso, devolução, documentos."""
        anunciar(BASE, {"pergunta": pergunta})
        chunks = retriever.buscar(pergunta, k=5, publico="cliente")
        return formatar_chunks(chunks) if chunks else "Nenhuma política encontrada."

    @tool(RASTREAR)
    def rastrear_embarque(chave_cte: str | None = None, nota_fiscal: int | None = None) -> str:
        """Mostra onde está um embarque do Cliente. Informe a chave do CT-e (44 dígitos) ou o
        número da nota fiscal, um dos dois."""
        chave = re.sub(r"\D", "", chave_cte or "") or None
        anunciar(RASTREAR, {"chave_cte": chave, "nota_fiscal": nota_fiscal})
        if chave and len(chave) != 44:
            return (
                "Não foi possível: a chave do CT-e tem 44 dígitos. Peça ao Cliente para conferir."
            )
        if chave is None and nota_fiscal is None:
            return "Não foi possível: falta a chave do CT-e ou o número da nota fiscal."

        def consulta(ariel: Ariel) -> str:
            achados = ariel.buscar(chave_cte=chave) if chave else ariel.buscar(nota=nota_fiscal)
            if not achados:
                return NAO_ENCONTRADO
            if len(achados) > 1:
                return (
                    "Mais de um embarque tem essa nota. Pergunte qual é, pela chave do CT-e:\n"
                    + "\n".join(descrever_embarque(e) for e in achados[:5])
                )
            return descrever_rastreio(ariel.rastrear(achados[0]))

        return no_ariel(consulta)

    @tool(LISTAR)
    def listar_embarques() -> str:
        """Lista os últimos embarques do Cliente, com a situação de cada um. Use quando ele
        perguntar pelos embarques sem dizer qual."""
        anunciar(LISTAR, {})

        def consulta(ariel: Ariel) -> str:
            linhas = [
                descrever_rastreio(ariel.rastrear(e), completo=False) for e in ariel.embarques()
            ]
            return "Últimos embarques:\n" + "\n".join(linhas) if linhas else "Nenhum embarque."

        return no_ariel(consulta)

    @tool(COTAR)
    def cotar_frete(
        uf_origem: Uf,
        uf_destino: Uf,
        peso_kg: Annotated[int, Field(gt=0, le=1_000_000)],
        volume_m3: Annotated[float, Field(ge=0, le=10_000)],
        valor_da_nota_reais: Annotated[float, Field(ge=0, le=10_000_000_000)],
    ) -> str:
        """Cota o frete entre dois estados. Pergunte antes o que faltar: origem, destino, peso em
        kg, volume em metros cúbicos e valor da nota em reais. Não contrata nada."""
        faltou = o_que_faltou_dizer(
            [str(m.content) for m in turno.messages if isinstance(m, HumanMessage)],
            peso_kg=peso_kg,
            volume_m3=volume_m3,
            valor_da_nota=valor_da_nota_reais,
        )
        if faltou:
            return (
                f"Não foi possível cotar: o Cliente ainda não disse {', '.join(faltou)}. "
                "Não invente nem estime: pergunte."
            )
        anunciar(COTAR, {"origem": uf_origem, "destino": uf_destino, "peso_kg": peso_kg})
        pedido = PedidoDeCotacao(
            origem=uf_origem,
            destino=uf_destino,
            peso_kg=peso_kg,
            cubagem_dm3=round(volume_m3 * 1000),
            valor_da_nota_centavos=round(valor_da_nota_reais * 100),
        )
        return no_ariel(lambda ariel: descrever_cotacao(ariel.cotar(pedido), pedido))

    @tool(CHAMADO)
    def abrir_chamado_para_atendente(
        motivo: str, chave_cte: str | None = None, nota_fiscal: int | None = None
    ) -> str:
        """Abre um Chamado para um Atendente humano. Use só depois de o Cliente concordar.
        Informe a chave do CT-e ou a nota fiscal quando o assunto for um embarque."""
        chave = re.sub(r"\D", "", chave_cte or "") or None
        anunciar(CHAMADO, {"motivo": motivo})
        embarque_id = None
        if chave or nota_fiscal is not None:
            # O vínculo ajuda o Atendente, mas não pode impedir o Chamado.
            try:
                ariel = abrir_ariel(turno.sessao_id)
                achados = ariel.buscar(chave_cte=chave) if chave else ariel.buscar(nota=nota_fiscal)
                embarque_id = achados[0].id if len(achados) == 1 else None
            except (SessaoDoArielVencida, ArielRecusou, ArielForaDoAr):
                log.warning("chamado aberto sem o vínculo com o embarque")
        chamado = abrir_chamado(
            trabalhador,
            chamados,
            conversa_id=turno.conversa_id,
            usuario_id=turno.usuario_id,
            embarque_id=embarque_id,
            messages=turno.messages,
        )
        return (
            f"Chamado aberto (categoria {chamado.categoria}, prioridade {chamado.prioridade}). "
            "Avise que um Atendente vai analisar e que a resposta chega nesta conversa."
        )

    # O operador vê os embarques de todos os clientes, e a cotação do Ariel exige dizer de quem é:
    # ela fica na tela de lá.
    do_cliente = [cotar_frete] if turno.papel == "CLIENTE" else []
    return [
        consultar_base_de_conhecimento,
        rastrear_embarque,
        listar_embarques,
        *do_cliente,
        abrir_chamado_para_atendente,
    ]


# --- textos que o modelo lê -------------------------------------------------------------------


def agora() -> str:
    dias = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
    momento = datetime.now(FUSO)
    return f"{dias[momento.weekday()]} {momento:%d/%m/%Y às %H:%M}"


def reais(centavos: int) -> str:
    inteiro, resto = divmod(centavos, 100)
    return f"R$ {inteiro:,}".replace(",", ".") + f",{resto:02d}"


def dia(data: date | None) -> str:
    return f"{data:%d/%m/%Y}" if data else "não informada"


# Como começa o que uma Ação do Ariel devolve quando deu certo.
_DADOS_DO_ARIEL = ("- CT-e", "Últimos embarques:", "Cotação de")


def dado_do_ariel(resultados: Sequence[str]) -> str | None:
    """O último resultado que o Cliente pode ler como está: escrito pelo código, sem modelo."""
    return next((r for r in reversed(resultados) if r.startswith(_DADOS_DO_ARIEL)), None)


def descrever_embarque(embarque: Embarque) -> str:
    return f"- CT-e {embarque.chave_cte or 'ainda não emitido'}, previsão {dia(embarque.previsao)}"


def descrever_rastreio(rastreio: Rastreio, *, completo: bool = True) -> str:
    estado = ESTADOS.get(rastreio.estado, rastreio.estado.lower())
    marcas = [
        nome for nome, tem in (("atraso", rastreio.atraso), ("avaria", rastreio.avaria)) if tem
    ]
    aviso = f". Com registro de {' e '.join(marcas)}" if marcas else ""
    resumo = f"{descrever_embarque(rastreio.embarque)}: {estado}{aviso}."
    if not completo:
        return resumo
    if not rastreio.ocorrencias:
        return f"{resumo}\nNenhuma ocorrência registrada pela transportadora."
    recentes = sorted(rastreio.ocorrencias, key=lambda o: o.em)[-MAXIMO_DE_OCORRENCIAS:]
    # A descrição vem da transportadora: é dado de terceiro, numa linha só, curta e sem link.
    linhas = [f"  - {o.em:%d/%m/%Y %H:%M}: {_descricao(o) or 'sem descrição'}" for o in recentes]
    return "\n".join([resumo, "Ocorrências informadas pela transportadora:", *linhas])


def _descricao(ocorrencia: Ocorrencia) -> str:
    return sem_links(" ".join(ocorrencia.descricao.split()))[:120]


def descrever_cotacao(cotacao: Cotacao, pedido: PedidoDeCotacao) -> str:
    rota = f"{pedido.origem} para {pedido.destino}"
    if not cotacao.opcoes:
        return f"Nenhuma transportadora atende {rota} com essa carga."
    validade = (cotacao.criada_em + VALIDADE_DA_COTACAO).astimezone(FUSO).date()
    linhas = [
        f"- {o.transportadora}: {reais(o.total_centavos)}, prazo de {o.prazo_dias_uteis} dias úteis"
        for o in cotacao.opcoes[:MAXIMO_DE_OPCOES]
    ]
    return (
        f"Cotação de {rota}, a primeira é a recomendada:\n"
        + "\n".join(linhas)
        + f"\nVale até {dia(validade)}. A contratação é feita no Ariel, não por aqui."
    )
