"use client";

import { MARCA } from "@/lib/marca";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import type { ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { NomeDaAcao } from "@/lib/api";
import { cx } from "@/lib/cx";
import { formatarHora } from "@/lib/formatos";
import { acao } from "@/lib/rotulos";
import type { MensagemNaTela } from "@/hooks/useConversa";
import { iconeDaAcao } from "@/components/icones";
import { BotaoDeIcone } from "@/components/ui/Botao";
import { Carregando } from "@/components/ui/Carregando";
import { Marca } from "@/components/ui/Marca";
import { Ponto } from "@/components/ui/Pilula";

const PLUGINS = [remarkGfm];

export function TextoMarkdown({ texto, escrevendo = false }: { texto: string; escrevendo?: boolean }) {
  return (
    <div className={cx("texto-markdown", escrevendo && "escrevendo")}>
      <ReactMarkdown
        remarkPlugins={PLUGINS}
        components={{
          // Um link aqui pode ter vindo de uma ocorrência ou de quem escreveu, na voz do Horatio:
          // aparece o endereço inteiro, sem virar clique.
          a: ({ href, children }) => (
            <span>
              {children}
              {children !== href && ` (${href})`}
            </span>
          ),
          img: ({ alt }) => <span>{alt}</span>,
        }}
      >
        {texto}
      </ReactMarkdown>
    </div>
  );
}

export function MensagemDoCliente({ mensagem }: { mensagem: MensagemNaTela }) {
  return (
    <li className="flex animate-surgir flex-col items-end">
      <span className="sr-only">Você disse:</span>
      <div className="max-w-[85%] rounded-[20px] rounded-br-md bg-marca px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap text-marca-texto shadow-suave [overflow-wrap:anywhere]">
        {mensagem.conteudo}
      </div>
      <span className="mt-1.5 flex items-center gap-1.5 pr-1 tabular-nums text-[10.5px] text-muted">
        {mensagem.pendente ? (
          <>
            <Carregando className="size-2.5" rotulo="Enviando" /> enviando
          </>
        ) : (
          <time dateTime={mensagem.criada_em}>{formatarHora(mensagem.criada_em)}</time>
        )}
      </span>
    </li>
  );
}

/** Linha do assistente: sem balão, direto sobre a página, com a marca à esquerda. */
function LinhaDoAssistente({ children, momento }: { children: ReactNode; momento?: string }) {
  return (
    <li className="flex animate-surgir gap-3.5">
      <Marca tamanho="xs" className="mt-[3px]" />
      <div className="min-w-0 flex-1">
        <p className="mb-1 flex items-baseline gap-2">
          <span className="text-[13px] font-medium text-ink">{MARCA.nome}</span>
          {momento && (
            <time dateTime={momento} className="tabular-nums text-[10.5px] text-muted">
              {formatarHora(momento)}
            </time>
          )}
        </p>
        {children}
      </div>
    </li>
  );
}

export type AoAvaliar = (mensagem: MensagemNaTela, ajudou: boolean | null) => void;

/** Sem `aoAvaliar`, como na conversa de um chamado, a nota não aparece. */
export function MensagemDoAssistente({ mensagem, aoAvaliar }: { mensagem: MensagemNaTela; aoAvaliar?: AoAvaliar }) {
  return (
    <LinhaDoAssistente momento={mensagem.criada_em}>
      <TextoMarkdown texto={mensagem.conteudo} />
      {mensagem.avaliavel && aoAvaliar && <Nota mensagem={mensagem} aoAvaliar={aoAvaliar} />}
    </LinhaDoAssistente>
  );
}

const NOTAS = [
  { valor: true, rotulo: "Esta resposta ajudou", icone: ThumbsUp },
  { valor: false, rotulo: "Esta resposta não ajudou", icone: ThumbsDown },
];

/** Tocar de novo na nota dada a retira. */
function Nota({ mensagem, aoAvaliar }: { mensagem: MensagemNaTela; aoAvaliar: AoAvaliar }) {
  return (
    <div className="mt-1.5 -ml-2 flex items-center gap-0.5">
      {NOTAS.map(({ valor, rotulo, icone }) => {
        const dada = mensagem.ajudou === valor;
        return (
          <BotaoDeIcone
            key={rotulo}
            icone={icone}
            rotulo={rotulo}
            tamanho="sm"
            aria-pressed={dada}
            className={cx("[&_svg]:size-4", dada && "bg-canvas-2 text-ink")}
            onClick={() => aoAvaliar(mensagem, dada ? null : valor)}
          />
        );
      })}
      <span className="ml-1 text-[12px] text-muted">
        {typeof mensagem.ajudou === "boolean" && "Obrigado pela nota."}
      </span>
    </div>
  );
}

export function RespostaEmConstrucao({ texto }: { texto: string }) {
  return (
    <LinhaDoAssistente>
      <div aria-busy="true">
        <TextoMarkdown texto={texto} escrevendo />
      </div>
    </LinhaDoAssistente>
  );
}

export function Digitando() {
  return (
    <LinhaDoAssistente>
      <span className="flex h-7 items-center gap-1" role="status">
        {[0, 1, 2].map((i) => (
          <span
            key={i}
            aria-hidden
            className="size-1.5 animate-onda rounded-full bg-ink-2"
            style={{ animationDelay: `${i * 0.16}s` }}
          />
        ))}
        <span className="sr-only">O assistente está pensando</span>
      </span>
    </LinhaDoAssistente>
  );
}

function detalheDosArgs(args: Record<string, unknown>): string | null {
  const valor = args.especialidade ?? args.pergunta ?? args.tipo;
  return typeof valor === "string" && valor ? valor : null;
}

export function AcaoEmAndamento({ nome, args }: { nome: NomeDaAcao; args: Record<string, unknown> }) {
  const Icone = iconeDaAcao(nome);
  const detalhe = detalheDosArgs(args);
  return (
    <li className="flex animate-surgir items-center gap-3.5 pl-[1px]" role="status">
      <span className="relative flex size-6 items-center justify-center rounded-lg bg-surface-2 ring-1 ring-line ring-inset">
        <Icone aria-hidden className="size-3.5 text-ink-2" strokeWidth={1.8} />
        <Ponto tom="faixa" pulsando className="absolute -top-0.5 -right-0.5" />
      </span>
      <span className="min-w-0 truncate text-[13.5px]">
        <span className="texto-brilhante font-medium">{acao(nome).andamento}</span>
        {detalhe && <span className="tabular-nums text-[12px] text-muted">: {detalhe}</span>}
      </span>
    </li>
  );
}

export function NotaDeSistema({ children }: { children: ReactNode }) {
  return (
    <li className="flex animate-surgir items-center gap-3 text-[12.5px] text-muted">
      <span className="h-px flex-1 bg-line" />
      <span className="max-w-[80%] text-center">{children}</span>
      <span className="h-px flex-1 bg-line" />
    </li>
  );
}
