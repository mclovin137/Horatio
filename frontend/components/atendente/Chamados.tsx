"use client";

import { ChevronRight, LifeBuoy, X } from "lucide-react";
import { useId, useState, type FormEvent } from "react";
import { lerConversaDoChamado, responderChamado, type ConversaDoChamado, type Prioridade, type Chamado } from "@/lib/api";
import { cx } from "@/lib/cx";
import { formatarMomento, formatarRelativo } from "@/lib/formatos";
import { categoria, prioridade as rotuloDePrioridade } from "@/lib/rotulos";
import { useRecurso } from "@/hooks/useRecurso";
import { MensagemDoAssistente, MensagemDoCliente } from "@/components/chat/Mensagens";
import { Botao, BotaoDeIcone } from "@/components/ui/Botao";
import { CabecalhoDeSecao } from "@/components/ui/CabecalhoDeSecao";
import { Gaveta } from "@/components/ui/Gaveta";
import { Pilula } from "@/components/ui/Pilula";
import { Segmentos } from "@/components/ui/Segmentos";
import { TOM_SOLIDO } from "@/components/ui/tons";
import { Esqueleto, Vazio } from "@/components/ui/Vazio";

type Filtro = "abertos" | Prioridade | "resolvidos";

type Props = {
  chamados: Chamado[] | null;
  aoResponder: () => void;
  aoErro: (erro: unknown) => void;
};

export function Chamados({ chamados, aoResponder, aoErro }: Props) {
  const [filtro, setFiltro] = useState<Filtro>("abertos");
  const [abertoId, setAbertoId] = useState<string | null>(null);
  const abertos = (chamados ?? []).filter((c) => c.status === "aberto");
  const visiveis =
    filtro === "resolvidos"
      ? (chamados ?? []).filter((c) => c.status === "resolvido")
      : abertos.filter((c) => filtro === "abertos" || c.prioridade === filtro);

  return (
    <section aria-labelledby="titulo-chamados">
      <CabecalhoDeSecao
        id="titulo-chamados"
        titulo="Chamados"
        descricao="Conversas que precisam de uma pessoa, já com resumo, categoria e prioridade."
        contagem={chamados ? abertos.length : undefined}
      >
        <Segmentos
          rotulo="Filtrar chamados"
          valor={filtro}
          aoMudar={setFiltro}
          opcoes={[
            { valor: "abertos", rotulo: "Abertos" },
            { valor: "alta", rotulo: "Alta" },
            { valor: "media", rotulo: "Média" },
            { valor: "baixa", rotulo: "Baixa" },
            { valor: "resolvidos", rotulo: "Resolvidos" },
          ]}
        />
      </CabecalhoDeSecao>

      <div className="overflow-hidden rounded-2xl bg-surface shadow-suave ring-1 ring-line">
        {chamados === null ? (
          <div className="divide-y divide-line">
            {[0, 1, 2].map((i) => (
              <div key={i} className="flex items-center gap-4 px-5 py-4">
                <Esqueleto className="h-3 w-12" />
                <Esqueleto className="h-3 flex-1" />
                <Esqueleto className="h-3 w-16" />
              </div>
            ))}
          </div>
        ) : visiveis.length === 0 ? (
          <Vazio icone={LifeBuoy} titulo={filtro === "abertos" ? "Nenhum chamado aberto" : "Nenhum chamado neste filtro"}>
            Quando o chatbot não conseguir resolver, a conversa chega aqui com um resumo.
          </Vazio>
        ) : (
          <table className="w-full table-fixed text-left">
            <thead className="border-b border-line bg-surface-2">
              <tr className="sobretitulo">
                <th scope="col" className="w-[118px] px-5 py-2.5 font-medium">Prioridade</th>
                <th scope="col" className="px-3 py-2.5 font-medium">Resumo</th>
                <th scope="col" className="hidden w-[120px] px-3 py-2.5 font-medium md:table-cell">Categoria</th>
                <th scope="col" className="hidden w-[118px] px-3 py-2.5 font-medium lg:table-cell">Cliente</th>
                <th scope="col" className="hidden w-[92px] px-3 py-2.5 font-medium sm:table-cell">Aberto</th>
                <th scope="col" className="w-12 px-3 py-2.5">
                  <span className="sr-only">Abrir</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {visiveis.map((chamado) => (
                <LinhaDoChamado key={chamado.id} chamado={chamado} aoAbrir={() => setAbertoId(chamado.id)} />
              ))}
            </tbody>
          </table>
        )}
      </div>

      <ConversaDoChamadoNaGaveta
        chamadoId={abertoId}
        aoFechar={() => setAbertoId(null)}
        aoResponder={() => {
          setAbertoId(null);
          aoResponder();
        }}
        aoErro={aoErro}
      />
    </section>
  );
}

function IndicadorDePrioridade({ valor }: { valor: string }) {
  const rotulo = rotuloDePrioridade(valor);
  return (
    <span className="inline-flex items-center gap-2">
      <span aria-hidden className="flex h-3 items-end gap-[2px]">
        {[1, 2, 3].map((nivel) => (
          <span
            key={nivel}
            className={cx("w-[3px] rounded-full", nivel <= rotulo.nivel ? TOM_SOLIDO[rotulo.tom] : "bg-line-strong")}
            style={{ height: `${4 + nivel * 2.5}px` }}
          />
        ))}
      </span>
      <span className="text-[12.5px] text-ink-2">{rotulo.rotulo}</span>
    </span>
  );
}

function LinhaDoChamado({ chamado, aoAbrir }: { chamado: Chamado; aoAbrir: () => void }) {
  return (
    <tr onClick={aoAbrir} className="group cursor-pointer align-top transition-colors hover:bg-surface-2">
      <td className="px-5 py-4">
        <IndicadorDePrioridade valor={chamado.prioridade} />
      </td>
      <td className="px-3 py-4">
        <button
          type="button"
          onClick={(evento) => {
            evento.stopPropagation();
            aoAbrir();
          }}
          className="line-clamp-2 text-left text-[13.5px] leading-relaxed text-ink"
        >
          {chamado.resumo}
        </button>
      </td>
      <td className="hidden px-3 py-4 md:table-cell">
        <Pilula>{categoria(chamado.categoria)}</Pilula>
      </td>
      <td className="hidden truncate px-3 py-4 tabular-nums text-[11.5px] text-muted lg:table-cell">{chamado.usuario_id}</td>
      <td className="hidden px-3 py-4 tabular-nums text-[11.5px] whitespace-nowrap text-muted sm:table-cell">
        <time dateTime={chamado.criado_em}>{formatarRelativo(chamado.criado_em)}</time>
      </td>
      <td className="px-3 py-4 text-right">
        <ChevronRight aria-hidden className="ml-auto size-4 text-muted transition group-hover:translate-x-0.5 group-hover:text-ink" />
      </td>
    </tr>
  );
}

type PropsDaGaveta = {
  chamadoId: string | null;
  aoFechar: () => void;
  aoResponder: () => void;
  aoErro: (erro: unknown) => void;
};

function ConversaDoChamadoNaGaveta({ chamadoId, aoFechar, aoResponder, aoErro }: PropsDaGaveta) {
  const conversa = useRecurso<ConversaDoChamado>(
    chamadoId ? `chamado:${chamadoId}` : null,
    () => lerConversaDoChamado(chamadoId ?? ""),
    { aoErro },
  );

  return (
    <Gaveta aberta={chamadoId !== null} aoFechar={aoFechar} rotulo="Conversa do chamado">
      <div className="shrink-0 border-b border-line px-6 py-5">
        <div className="flex items-start justify-between gap-4">
          <p className="sobretitulo">
            Chamado {chamadoId?.slice(0, 8)}
          </p>
          <BotaoDeIcone icone={X} rotulo="Fechar" tamanho="sm" className="-mt-1.5 -mr-2" onClick={aoFechar} />
        </div>
        {conversa.dados ? (
          <>
            <p className="mt-3 text-[15px] leading-relaxed text-ink">{conversa.dados.chamado.resumo}</p>
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <Pilula tom={rotuloDePrioridade(conversa.dados.chamado.prioridade).tom} ponto>
                Prioridade {rotuloDePrioridade(conversa.dados.chamado.prioridade).rotulo.toLowerCase()}
              </Pilula>
              <Pilula>{categoria(conversa.dados.chamado.categoria)}</Pilula>
              {conversa.dados.chamado.embarque_id !== null && <Pilula>Embarque {conversa.dados.chamado.embarque_id}</Pilula>}
              <span className="tabular-nums text-[11px] text-muted">
                {conversa.dados.chamado.usuario_id}, {formatarMomento(conversa.dados.chamado.criado_em)}
              </span>
            </div>
          </>
        ) : (
          <div className="mt-4 space-y-2.5">
            <Esqueleto className="h-3.5 w-full" />
            <Esqueleto className="h-3.5 w-2/3" />
          </div>
        )}
      </div>

      <div
        tabIndex={0}
        role="region"
        aria-label="Mensagens da conversa"
        className="min-h-0 flex-1 overflow-y-auto bg-surface px-6 py-6 focus-visible:-outline-offset-2"
      >
        {conversa.dados ? (
          conversa.dados.mensagens.length === 0 ? (
            <p className="text-[13px] text-muted">Esta conversa não tem mensagens gravadas.</p>
          ) : (
            <ol className="flex flex-col gap-6" aria-label="Mensagens da conversa">
              {conversa.dados.mensagens.map((mensagem) =>
                mensagem.papel === "cliente" ? (
                  <MensagemDoCliente key={mensagem.id} mensagem={mensagem} />
                ) : (
                  <MensagemDoAssistente key={mensagem.id} mensagem={mensagem} />
                ),
              )}
            </ol>
          )
        ) : (
          <div className="space-y-6">
            <Esqueleto className="ml-auto h-10 w-2/3 rounded-[20px]" />
            <Esqueleto className="h-16 w-5/6" />
          </div>
        )}
      </div>
      {conversa.dados && <Resposta key={chamadoId} chamado={conversa.dados.chamado} aoResponder={aoResponder} aoErro={aoErro} />}
    </Gaveta>
  );
}

const MINIMO = 5;
const MAXIMO = 2000;

type PropsDaResposta = { chamado: Chamado; aoResponder: () => void; aoErro: (erro: unknown) => void };

/** Responder resolve o chamado; um resolvido mostra o que foi respondido. */
function Resposta({ chamado, aoResponder, aoErro }: PropsDaResposta) {
  const id = useId();
  const [texto, setTexto] = useState("");
  const [enviando, setEnviando] = useState(false);

  if (chamado.status === "resolvido") {
    return (
      <p className="shrink-0 border-t border-line bg-surface-2 px-6 py-4 text-[12.5px] text-muted">
        Resolvido por {chamado.respondido_por}
        {chamado.resolvido_em && `, ${formatarMomento(chamado.resolvido_em)}`}
      </p>
    );
  }

  async function enviar(evento: FormEvent) {
    evento.preventDefault();
    setEnviando(true);
    try {
      await responderChamado(chamado.id, texto.trim());
      aoResponder();
    } catch (erro) {
      aoErro(erro);
      setEnviando(false);
    }
  }

  return (
    <form onSubmit={enviar} className="shrink-0 border-t border-line bg-surface-2 px-6 py-4">
      <label htmlFor={id} className="block text-[12.5px] font-medium text-ink-2">
        Resposta ao cliente
      </label>
      <textarea
        id={id}
        value={texto}
        rows={3}
        maxLength={MAXIMO}
        disabled={enviando}
        onChange={(evento) => setTexto(evento.target.value)}
        className="mt-1.5 w-full resize-y rounded-xl bg-surface px-3 py-2.5 text-base leading-relaxed ring-1 ring-line outline-none ring-inset focus:ring-[1.5px] focus:ring-ink/40 sm:text-[13.5px]"
      />
      <div className="mt-2.5 flex items-center justify-between gap-3">
        <span className="text-[12px] text-muted">Chega na conversa como você escrever.</span>
        <Botao type="submit" tamanho="sm" carregando={enviando} disabled={texto.trim().length < MINIMO}>
          Responder e resolver
        </Botao>
      </div>
    </form>
  );
}
