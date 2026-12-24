// Todo rótulo que a tela mostra para um valor da API, num lugar só, em pt-BR.
// O `tom` escolhe a cor semântica (ver components/ui/tons.ts); nenhuma regra de domínio aqui.

import type {
  Categoria,
  NoDoGrafo,
  NomeDaAcao,
  Prioridade,
  EstadoDoEmbarque,
  StatusDaConversa,
} from "./api";

export type Tom = "neutro" | "sucesso" | "alerta" | "perigo" | "info" | "faixa";
export type RotuloComTom = { rotulo: string; tom: Tom };

function comPadrao<V>(mapa: Record<string, V>, padrao: (chave: string) => V) {
  return (chave: string): V => mapa[chave] ?? padrao(chave);
}

const semTom = (chave: string): RotuloComTom => ({ rotulo: chave, tom: "neutro" });

export const statusDaConversa = comPadrao<RotuloComTom>(
  {
    aberta: { rotulo: "Aberta", tom: "neutro" },
    escalada: { rotulo: "Com atendente", tom: "info" },
    resolvida: { rotulo: "Resolvida", tom: "sucesso" },
  } satisfies Record<StatusDaConversa, RotuloComTom>,
  semTom,
);

export const estadoDoEmbarque = comPadrao<RotuloComTom>(
  {
    CRIADO: { rotulo: "Contratado", tom: "neutro" },
    CTE_AUTORIZADO: { rotulo: "Aguardando coleta", tom: "neutro" },
    COLETADO: { rotulo: "Coletado", tom: "info" },
    EM_TRANSITO: { rotulo: "Em trânsito", tom: "info" },
    SAIU_PARA_ENTREGA: { rotulo: "Saiu para entrega", tom: "info" },
    ENTREGUE: { rotulo: "Entregue", tom: "sucesso" },
    DEVOLVIDO: { rotulo: "Devolvido", tom: "alerta" },
    CANCELADO: { rotulo: "Cancelado", tom: "neutro" },
  } satisfies Record<EstadoDoEmbarque, RotuloComTom>,
  semTom,
);

export type RotuloDeAcao = { rotulo: string; andamento: string };

export const acao = comPadrao<RotuloDeAcao>(
  {
    consultar_base_de_conhecimento: {
      rotulo: "Consultar regras",
      andamento: "Buscando nas regras de transporte",
    },
    rastrear_embarque: { rotulo: "Rastrear embarque", andamento: "Rastreando o embarque" },
    listar_embarques: { rotulo: "Listar embarques", andamento: "Buscando os seus embarques" },
    cotar_frete: { rotulo: "Cotar frete", andamento: "Calculando o frete" },
    abrir_chamado: { rotulo: "Chamar um atendente", andamento: "Chamando um atendente" },
  } satisfies Record<NomeDaAcao, RotuloDeAcao>,
  (chave) => ({ rotulo: chave, andamento: `Executando ${chave}` }),
);

export type RotuloDeNo = { rotulo: string; descricao: string };

export const noDoGrafo = comPadrao<RotuloDeNo>(
  {
    carregar_memoria: {
      rotulo: "Quem está falando",
      descricao: "Atendimentos anteriores, preferências e instruções",
    },
    guardrail_entrada: {
      rotulo: "Conferência da mensagem",
      descricao: "Manipulação, fora de escopo e dado sensível",
    },
    roteador: { rotulo: "Tipo de pedido", descricao: "Qual caminho a mensagem segue" },
    recuperar_contexto: {
      rotulo: "Busca nas regras",
      descricao: "Busca híbrida na base de conhecimento",
    },
    gerar_resposta: { rotulo: "Resposta escrita", descricao: "Gerador com os trechos das regras" },
    agente: { rotulo: "Consulta ao Ariel", descricao: "Gerador com as Ações de rastreio e cotação" },
    guardrail_saida: {
      rotulo: "Conferência da resposta",
      descricao: "Número sem fonte, invenção, promessa e vazamento",
    },
    escalar: { rotulo: "Atendente chamado", descricao: "Chamado aberto para um Atendente" },
    salvar_memoria: { rotulo: "Registro do atendimento", descricao: "Ações, desfecho e preferências" },
  } satisfies Record<NoDoGrafo, RotuloDeNo>,
  (chave) => ({ rotulo: chave, descricao: "" }),
);

/** Por que um Guardrail barrou a mensagem ou reprovou a resposta. */
export const motivoDoGuardrail = comPadrao<string>(
  {
    manipulacao: "tentativa de manipulação",
    fora_de_escopo: "fora de escopo",
    dado_sensivel: "dado sensível",
    fora_do_contexto: "sem apoio nos documentos",
    sem_lastro: "número sem fonte",
    link: "link na resposta",
    compromisso: "compromisso que não pode assumir",
    frustracao: "cliente frustrado",
    promessa_indevida: "promessa indevida",
    vazamento: "vazamento",
    resposta_vazia: "resposta vazia",
    guardrail_fora_do_ar: "guardrail fora do ar",
  },
  (chave) => chave.replaceAll("_", " "),
);

export type RotuloDePrioridade = RotuloComTom & { nivel: 1 | 2 | 3 };

export const prioridade = comPadrao<RotuloDePrioridade>(
  {
    baixa: { rotulo: "Baixa", tom: "neutro", nivel: 1 },
    media: { rotulo: "Média", tom: "alerta", nivel: 2 },
    alta: { rotulo: "Alta", tom: "perigo", nivel: 3 },
  } satisfies Record<Prioridade, RotuloDePrioridade>,
  (chave) => ({ rotulo: chave, tom: "neutro", nivel: 1 }),
);

export const categoria = comPadrao<string>(
  {
    rastreio: "Rastreio",
    avaria: "Avaria",
    atraso: "Atraso",
    devolucao: "Devolução",
    cotacao: "Cotação",
    documento: "Documento",
    cobranca: "Cobrança",
    outro: "Outro",
  } satisfies Record<Categoria, string>,
  (chave) => chave,
);
