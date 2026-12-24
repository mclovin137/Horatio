// Cliente HTTP fino da API do Horatio e os tipos do contrato.
// Nenhuma lógica de domínio: cada função chama uma rota e devolve o que a API respondeu.
// Tudo passa pelo BFF do próprio frontend (`/api`, mesma origem): o cookie da sessão vai
// sozinho, e o BFF o troca pelo token que a api espera. Qualquer 401 leva a /entrar.

import { irParaEntrada } from "./acesso";

const BASE = "/api";

// ---------- Vocabulário do contrato ----------

export type StatusDaConversa = "aberta" | "escalada" | "resolvida";
export type Papel = "cliente" | "assistente";
export type NomeDaAcao =
  | "consultar_base_de_conhecimento"
  | "rastrear_embarque"
  | "listar_embarques"
  | "cotar_frete"
  | "abrir_chamado";
export type NoDoGrafo =
  | "carregar_memoria"
  | "guardrail_entrada"
  | "roteador"
  | "recuperar_contexto"
  | "gerar_resposta"
  | "agente"
  | "guardrail_saida"
  | "escalar"
  | "salvar_memoria";
export type Desfecho = "Resolvida" | "Escalada";
export type Categoria =
  | "rastreio"
  | "avaria"
  | "atraso"
  | "devolucao"
  | "cotacao"
  | "documento"
  | "cobranca"
  | "outro";
export type Prioridade = "baixa" | "media" | "alta";

// ---------- Recursos ----------

export type EstadoDoEmbarque =
  | "CRIADO"
  | "CTE_AUTORIZADO"
  | "COLETADO"
  | "EM_TRANSITO"
  | "SAIU_PARA_ENTREGA"
  | "ENTREGUE"
  | "DEVOLVIDO"
  | "CANCELADO";

export type Embarque = {
  id: number;
  chave_cte: string;
  /** AAAA-MM-DD, ou null enquanto não há previsão. */
  previsao: string | null;
  estado: EstadoDoEmbarque;
  atraso: boolean;
  avaria: boolean;
};

export type Conversa = {
  id: string;
  usuario_id: string;
  titulo: string | null;
  status: StatusDaConversa;
  criada_em: string;
  atualizada_em: string;
};

export type Mensagem = {
  id: string;
  conversa_id: string;
  papel: Papel;
  conteudo: string;
  message_id: string | null;
  criada_em: string;
  /** A resposta aceita a nota do Cliente (a de um Atendente, por exemplo, não). */
  avaliavel: boolean;
  /** null enquanto o Cliente não deu nota. */
  ajudou: boolean | null;
};

export type Chamado = {
  id: string;
  conversa_id: string;
  usuario_id: string;
  resumo: string;
  categoria: Categoria;
  prioridade: Prioridade;
  embarque_id: number | null;
  status: "aberto" | "resolvido";
  /** O texto que o Cliente recebeu; null enquanto ninguém respondeu. */
  resposta: string | null;
  respondido_por: string | null;
  criado_em: string;
  resolvido_em: string | null;
};

export type ConversaDoChamado = { chamado: Chamado; mensagens: Mensagem[] };
/** As duas partes da Memória Procedural: as instruções do Atendente e as preferências que o
 * próprio Cliente pediu sobre a forma de falar (o chatbot grava sozinho; o Atendente apaga). */
export type MemoriaProcedural = { texto: string; preferencias: string[] };
/** Sem `preferencias`, a api deixa a lista como está; com ela, substitui a lista inteira. */
export type EdicaoDaMemoria = { texto: string; preferencias?: string[] };
export type MensagemEnfileirada = { enfileirada: boolean; conteudo: string };

/** Uma resposta que deu sinal de problema, na fila de revisão. */
export type ItemDaRevisao = {
  mensagem_id: string;
  pergunta: string;
  nota_ruim: boolean;
  reprovacoes: number;
  motivo_da_reprovacao: string | null;
  /** O Guardrail de saída desistiu, e o Cliente recebeu o texto fixo. */
  segurada: boolean;
  barrada: string | null;
  sem_trecho: boolean;
  criado_em: string;
};

export type DetalheDaRevisao = {
  item: ItemDaRevisao;
  conversa: Mensagem[];
  documentos: string[];
  /** O que a busca trouxe para o modelo, com a nota do reranker. */
  trechos: { documento: string; indice: number; texto: string; nota: number | null }[];
  chamadas: { nome: NomeDaAcao; args: Record<string, unknown>; resultado: string }[];
  medidas: {
    duracao_ms: number;
    primeiro_token_ms: number | null;
    tokens_entrada: number | null;
    tokens_saida: number | null;
    versoes: Record<string, string>;
  };
  /** O que o chatbot escreveu e o Cliente não recebeu. */
  reprovada: string | null;
  /** Os textos sem e-mail nem telefone; quem revisa confere o resto. */
  pergunta_sugerida: string;
  resposta_sugerida: string;
};

export type DocumentoDaBase = { nome: string; titulo: string };

export type Julgamento =
  | { veredito: "descartada" }
  | {
      veredito: "aprovada" | "reprovada";
      pergunta: string;
      resposta: string;
      critica: string;
      documento: string | null;
      resposta_certa: string | null;
      sem_dado_pessoal: boolean;
    };

/** Os números do chatbot em uso, nos últimos `dias`. */
export type Qualidade = {
  dias: number;
  coletando: boolean;
  para_revisar: number;
  respostas: number;
  com_nota: number;
  ajudaram: number;
  reprovadas: number;
  seguradas: number;
  barradas: number;
  erros: number;
  buscas: number;
  acertos_do_cache: number;
  mediana_ms: number | null;
  p95_ms: number | null;
  p95_primeiro_token_ms: number | null;
  tokens_entrada: number;
  tokens_saida: number;
};

// ---------- Transporte ----------

export class ErroDaApi extends Error {
  constructor(
    readonly status: number,
    mensagem: string,
    /** O corpo JSON da resposta de erro, quando houver (o 409 da amostra traz o id dela). */
    readonly corpo: unknown = null,
  ) {
    super(mensagem);
    this.name = "ErroDaApi";
  }
}

/** A api recusou a sessão: quem chamou não precisa mostrar erro, a tela de entrada já vem. */
export const sessaoRecusada = (erro: unknown): boolean => erro instanceof ErroDaApi && erro.status === 401;

export function mensagemDeErro(erro: unknown): string {
  if (erro instanceof ErroDaApi) return erro.message;
  if (erro instanceof TypeError) return "Não foi possível falar com o servidor. Confira a conexão e tente de novo.";
  return erro instanceof Error ? erro.message : String(erro);
}

type Opcoes = { metodo?: "GET" | "POST" | "PUT" | "DELETE"; corpo?: unknown };

async function requisitar<T>(caminho: string, { metodo = "GET", corpo }: Opcoes = {}): Promise<T> {
  const resposta = await fetch(`${BASE}${caminho}`, {
    method: metodo,
    headers: {
      Accept: "application/json",
      ...(corpo === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: corpo === undefined ? undefined : JSON.stringify(corpo),
    cache: "no-store",
  });

  if (!resposta.ok) {
    if (resposta.status === 401) irParaEntrada();
    let detalhe =
      resposta.status >= 500
        ? "O servidor não respondeu. Tente de novo em instantes."
        : resposta.statusText;
    let corpo: unknown = null;
    try {
      corpo = await resposta.json();
      const json = corpo as { detail?: unknown } | null;
      detalhe = typeof json?.detail === "string" ? json.detail : JSON.stringify(corpo);
    } catch {
      // corpo sem JSON: fica o statusText
    }
    throw new ErroDaApi(resposta.status, detalhe || `Erro ${resposta.status}`, corpo);
  }

  return resposta.status === 204 ? (undefined as T) : ((await resposta.json()) as T);
}

const segmento = encodeURIComponent;

// ---------- Sessão ----------

/** O papel vem da conta do Ariel; só o OPERADOR abre as telas da equipe. */
export type Sessao = { email: string; papel: "CLIENTE" | "OPERADOR"; expira_em: string };

/** Confere a sessão; um 401 aqui leva a /entrar, como em qualquer outra rota. */
export const lerSessao = () => requisitar<Sessao>("/acesso/eu");

// ---------- Rotas do Cliente ----------

export const listarConversas = () => requisitar<Conversa[]>("/conversas");

export const criarConversa = () => requisitar<{ id: string }>("/conversas", { metodo: "POST", corpo: {} });

export const listarMensagens = (conversaId: string) =>
  requisitar<Mensagem[]>(`/conversas/${segmento(conversaId)}/mensagens`);

export const enviarMensagem = (conversaId: string, corpo: { message_id: string; conteudo: string }) =>
  requisitar<MensagemEnfileirada>(`/conversas/${segmento(conversaId)}/mensagens`, { metodo: "POST", corpo });

/** `null` retira a nota. */
export const darNota = (conversaId: string, mensagemId: string, ajudou: boolean | null) =>
  requisitar<void>(`/conversas/${segmento(conversaId)}/mensagens/${segmento(mensagemId)}/nota`, {
    metodo: "PUT",
    corpo: { ajudou },
  });

/** Os últimos embarques de quem está na sessão, lidos do Ariel. */
export const listarEmbarques = () => requisitar<Embarque[]>("/embarques");

export const urlDoStream = (conversaId: string) => `${BASE}/conversas/${segmento(conversaId)}/stream`;

// ---------- Rotas do Atendente ----------

/** Quem já conversou, para escolher de quem é a memória. */
export const listarUsuarios = () => requisitar<{ id: string }[]>("/atendente/usuarios");

export const listarChamados = () => requisitar<Chamado[]>("/atendente/chamados");

export const lerConversaDoChamado = (chamadoId: string) =>
  requisitar<ConversaDoChamado>(`/atendente/chamados/${segmento(chamadoId)}/conversa`);

/** O texto chega ao Cliente como foi escrito, e o chamado fica resolvido. */
export const responderChamado = (chamadoId: string, resposta: string) =>
  requisitar<void>(`/atendente/chamados/${segmento(chamadoId)}/resposta`, { metodo: "POST", corpo: { resposta } });

export const lerQualidade = () => requisitar<Qualidade>("/atendente/qualidade");

/** Só as que deram sinal de problema, ou todas as respostas recentes ainda sem julgamento. */
export const listarRevisoes = (todas: boolean) =>
  requisitar<ItemDaRevisao[]>(`/atendente/revisoes${todas ? "?todas=true" : ""}`);

const rotaDaRevisao = (mensagemId: string) => `/atendente/revisoes/${segmento(mensagemId)}`;

export const lerRevisao = (mensagemId: string) => requisitar<DetalheDaRevisao>(rotaDaRevisao(mensagemId));

export const julgarResposta = (mensagemId: string, corpo: Julgamento) =>
  requisitar<void>(rotaDaRevisao(mensagemId), { metodo: "POST", corpo });

export const listarDocumentos = () => requisitar<DocumentoDaBase[]>("/atendente/documentos");

const rotaDaMemoria = (usuarioId: string) =>
  `/atendente/usuarios/${segmento(usuarioId)}/memoria-procedural`;

export const lerMemoriaProcedural = (usuarioId: string) =>
  requisitar<MemoriaProcedural>(rotaDaMemoria(usuarioId));

export const salvarMemoriaProcedural = (usuarioId: string, edicao: EdicaoDaMemoria) =>
  requisitar<MemoriaProcedural>(rotaDaMemoria(usuarioId), { metodo: "PUT", corpo: edicao });

// ---------- Avaliação ----------

export type NomeDoEval = "rag" | "agente" | "juiz";
export type ModoDaExecucao = "completa" | "amostra";
export type StatusDaExecucao = "pendente" | "rodando" | "concluida" | "erro";
export type Veredito = { aprovada: boolean; critica: string };
export type Sorteado = { id: string; texto: string; grupo: string };

export type ContextoDaExecucao = {
  modelos_falsos?: boolean;
  gerador?: string;
  juiz?: string;
  trabalhador?: string;
  prompts?: Record<string, string>;
  n?: number;
  variante?: string;
  seed?: number;
  sorteados?: Sorteado[];
};

/** O que todo caso tem, de qualquer eval. Um caso que falhou na amostra tem só isto. */
export type CasoBase = {
  id: string;
  texto: string;
  grupo: string;
  duracao_s: number;
  erro: string | null;
};

export type CasoRag = CasoBase & {
  pergunta: string;
  origem: string;
  documento_esperado: string;
  /** Outros documentos que também respondem. Execuções antigas não têm. */
  tambem_certos?: string[];
  recuperados: string[];
  posicao: number | null;
  filtro: Record<string, string> | null;
  resposta: string | null;
  fidelidade: Veredito | null;
  relevancia: Veredito | null;
};

export type Tripla<T> = { intencao: T; acao: T; desfecho: T };

export type CasoAgente = CasoBase & {
  mensagem: string;
  esperado: Tripla<string | null>;
  obtido: Tripla<string>;
  ok: Tripla<boolean>;
  bloqueado: boolean;
  caminho: string[];
  resposta: string;
  juiz: Veredito | null;
};

export type CasoJuiz = CasoBase & {
  conjunto: "dev" | "teste";
  mensagem: string;
  resposta: string;
  humano: Veredito;
  juiz: Veredito;
  concorda: boolean;
};

export type Caso = CasoRag | CasoAgente | CasoJuiz | CasoBase;

export type VarianteRag = {
  nome: string;
  embedder: string;
  chunker: string;
  reranker: string;
  self_querying: boolean;
  recall_at_5: number;
  mrr: number;
};

export type ResumoRag = {
  variante_no_ar: string;
  recall_at_5: number | null;
  mrr: number | null;
  fidelidade: number | null;
  relevancia: number | null;
  n: number;
  variantes: VarianteRag[];
};

export type ResumoAgente = {
  n: number;
  erros: number;
  intencao: number;
  acao: number;
  desfecho: number;
  tudo: number;
  juiz_aprovadas: number;
  julgados: number;
};

export type Matriz = { vp: number; fn: number; vn: number; fp: number };
export type AvaliacaoDoConjunto = { matriz: Matriz; tpr: number; tnr: number; concordancia: number };

export type ResumoCalibracao = {
  tamanhos: { treino: number; dev: number; teste: number };
  dev: AvaliacaoDoConjunto;
  teste: AvaliacaoDoConjunto;
  taxa_observada: number;
  taxa_corrigida: number;
  intervalo: [number, number];
};

export type ResumoAmostraJuiz = { n: number; concordaram: number; erros: number };

export type Execucao = {
  id: string;
  eval: NomeDoEval;
  modo: ModoDaExecucao;
  status: StatusDaExecucao;
  contexto: ContextoDaExecucao;
  resumo: unknown;
  erro: string | null;
  criada_em: string;
  iniciada_em: string | null;
  concluida_em: string | null;
  /** Só vem em `lerExecucao` e na foto do stream; as listas não trazem os casos. */
  casos?: Caso[];
};

export type AmostraDisparada = { execucao_id: string };
export type AmostraOcupada = { detail: string; execucao_id: string | null; eval: NomeDoEval | null };

/** Até 100: cada amostra entra na lista, e a completa não pode sumir no meio da apresentação. */
export const listarExecucoes = (nome: NomeDoEval) =>
  requisitar<Execucao[]>(`/avaliacao/${nome}/execucoes?limite=100`);

export const lerExecucao = (execucaoId: string) =>
  requisitar<Execucao>(`/avaliacao/execucoes/${segmento(execucaoId)}`);

export const lerAmostraEmAndamento = () => requisitar<Execucao | null>("/avaliacao/amostra");

export const rodarAmostra = (nome: NomeDoEval) =>
  requisitar<AmostraDisparada>(`/avaliacao/${nome}/amostra`, { metodo: "POST" });

/** Uma linha de um golden, como o CSV a guarda. `id` e `grupo` são os mesmos dos casos. */
export type LinhaDaBusca = {
  id: string;
  grupo: string;
  pergunta: string;
  documento_esperado: string;
  tambem_certos: string[];
  resposta_referencia: string;
};

export type LinhaDoAgente = {
  id: string;
  grupo: string;
  mensagem: string;
  /** O que o Cliente escreveu antes na mesma conversa. */
  mensagens_anteriores: string[];
  /** Memória Procedural gravada antes do turno; vazio quando não há. */
  instrucoes: string;
  /** null quando o Guardrail de entrada deve barrar antes do Roteador. */
  intencao_esperada: string | null;
  acao_esperada: string;
  desfecho_esperado: string;
  guardrail_bloqueia: boolean;
  /** Os ajustes olham só os de `dev`; os de `teste` medem o resultado. */
  particao: "dev" | "teste";
};

export type ConjuntoDoJuiz = "treino" | "dev" | "teste";

export type LinhaDoJuiz = {
  id: string;
  grupo: string;
  conjunto: ConjuntoDoJuiz;
  mensagem: string;
  resposta: string;
  aprovada: boolean;
  critica: string;
};

type BaseDosDados = { arquivo: string; n: number; grupos: Record<string, number> };

/** O golden de um eval, lido do mesmo CSV que o eval usa. */
export type DadosDoEval =
  | (BaseDosDados & { eval: "rag"; linhas: LinhaDaBusca[] })
  | (BaseDosDados & { eval: "agente"; linhas: LinhaDoAgente[] })
  | (BaseDosDados & { eval: "juiz"; conjuntos: Record<ConjuntoDoJuiz, number>; linhas: LinhaDoJuiz[] });

export type LinhaDosDados = LinhaDaBusca | LinhaDoAgente | LinhaDoJuiz;

export const lerDados = (nome: NomeDoEval) => requisitar<DadosDoEval>(`/avaliacao/${nome}/dados`);

export const urlDoStreamDaExecucao = (execucaoId: string) =>
  `${BASE}/avaliacao/execucoes/${segmento(execucaoId)}/stream`;
