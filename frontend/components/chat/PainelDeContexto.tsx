"use client";

import { Activity, CloudOff, Flag, RotateCw, Truck, X } from "lucide-react";
import type { ReactNode } from "react";
import { mensagemDeErro, type Desfecho, type Embarque } from "@/lib/api";
import { cx } from "@/lib/cx";
import { formatarDiaDoCalendario, formatarHora } from "@/lib/formatos";
import { acao, estadoDoEmbarque, noDoGrafo } from "@/lib/rotulos";
import type { Passo } from "@/hooks/useConversa";
import { iconeDaAcao, iconeDoNo } from "@/components/icones";
import { Botao, BotaoDeIcone } from "@/components/ui/Botao";
import { Carregando } from "@/components/ui/Carregando";
import { Gaveta } from "@/components/ui/Gaveta";
import { Pilula, PilulaDe, Ponto } from "@/components/ui/Pilula";
import { Segmentos } from "@/components/ui/Segmentos";
import { Esqueleto, Vazio } from "@/components/ui/Vazio";

export type Aba = "embarques" | "bastidores";

export type EstadoDoPainel = {
  /** Coluna fixa em telas largas. */
  aberto: boolean;
  /** Gaveta sobreposta em telas estreitas. */
  naGaveta: boolean;
  aba: Aba;
  definirAba: (aba: Aba) => void;
  alternar: () => void;
  /** Fecha a coluna e a gaveta. */
  fechar: () => void;
  /** Fecha só a gaveta (a coluna das telas largas continua como está). */
  fecharGaveta: () => void;
};

type Props = {
  painel: EstadoDoPainel;
  embarques: Embarque[] | null;
  erroDosEmbarques: unknown;
  aoRecarregarEmbarques: () => void;
  aoUsarEmbarque: (embarque: Embarque) => void;
  /** Só a equipe vê o caminho da mensagem dentro do grafo. */
  comBastidores: boolean;
  passos: Passo[];
  desfecho: Desfecho | null;
  trabalhando: boolean;
};

/** Contexto do atendimento: os embarques e, para a equipe, os bastidores do grafo ao vivo. */
export function PainelDeContexto({ painel, ...conteudo }: Props) {
  const corpo = <Conteudo painel={painel} {...conteudo} />;
  return (
    <>
      {painel.aberto && (
        <aside
          aria-label="Contexto do atendimento"
          className="hidden w-[340px] shrink-0 flex-col border-l border-line bg-surface-2 xl:flex"
        >
          {corpo}
        </aside>
      )}
      <Gaveta
        aberta={painel.naGaveta}
        aoFechar={painel.fecharGaveta}
        rotulo="Contexto do atendimento"
        largura="max-w-[360px]"
        className="bg-surface-2 xl:hidden"
      >
        {corpo}
      </Gaveta>
    </>
  );
}

function Conteudo({ painel, passos, desfecho, trabalhando, comBastidores, ...dosEmbarques }: Props) {
  const aba = comBastidores ? painel.aba : "embarques";
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-14 shrink-0 items-center gap-2 border-b border-line px-3">
        {comBastidores ? (
          <Segmentos
            rotulo="Contexto do atendimento"
            className="flex-1"
            valor={aba}
            aoMudar={painel.definirAba}
            opcoes={[
              { valor: "embarques", rotulo: "Embarques" },
              {
                valor: "bastidores",
                rotulo: (
                  <>
                    Bastidores
                    {trabalhando && <Ponto tom="faixa" pulsando />}
                  </>
                ),
              },
            ]}
          />
        ) : (
          <h2 className="flex-1 px-1 text-[13.5px] font-medium">Embarques</h2>
        )}
        <BotaoDeIcone icone={X} rotulo="Fechar painel de contexto" tamanho="sm" onClick={painel.fechar} />
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {aba === "embarques" ? (
          <Embarques {...dosEmbarques} />
        ) : (
          <Bastidores passos={passos} desfecho={desfecho} trabalhando={trabalhando} />
        )}
      </div>
    </div>
  );
}

function Titulo({ children, contagem }: { children: ReactNode; contagem?: number }) {
  return (
    <div className="mb-3 flex items-baseline justify-between">
      <h2 className="text-[13px] font-medium text-ink">{children}</h2>
      {contagem !== undefined && <span className="tabular-nums text-[11px] text-muted">{contagem}</span>}
    </div>
  );
}

function Embarques({
  embarques,
  erroDosEmbarques: erro,
  aoRecarregarEmbarques,
  aoUsarEmbarque,
}: Pick<Props, "embarques" | "erroDosEmbarques" | "aoRecarregarEmbarques" | "aoUsarEmbarque">) {
  const recarregar = (
    <Botao variante="fantasma" tamanho="sm" icone={RotateCw} className="mt-3 w-full" onClick={aoRecarregarEmbarques}>
      Atualizar
    </Botao>
  );
  if (erro !== null) {
    return (
      <Vazio icone={CloudOff} titulo="Os embarques não carregaram">
        <p>{mensagemDeErro(erro)}</p>
        {recarregar}
      </Vazio>
    );
  }
  if (embarques === null) {
    return (
      <div className="space-y-2" role="status" aria-label="Carregando embarques">
        {[0, 1].map((i) => (
          <Esqueleto key={i} className="h-[104px] rounded-xl" />
        ))}
      </div>
    );
  }
  if (embarques.length === 0) {
    return (
      <Vazio icone={Truck} titulo="Nenhum embarque">
        Os embarques contratados no Ariel aparecem aqui.
      </Vazio>
    );
  }
  return (
    <section>
      <Titulo contagem={embarques.length}>Últimos embarques</Titulo>
      <ul className="space-y-2">
        {embarques.map((embarque, indice) => (
          <li key={embarque.id} className="animate-surgir" style={{ animationDelay: `${indice * 40}ms` }}>
            <button
              type="button"
              onClick={() => aoUsarEmbarque(embarque)}
              title="Perguntar sobre este embarque"
              className="w-full rounded-xl bg-surface p-3.5 text-left shadow-suave ring-1 ring-line transition ring-inset hover:shadow-elevada hover:ring-line-strong"
            >
              <span className="flex flex-wrap items-center gap-1.5">
                <PilulaDe rotulo={estadoDoEmbarque(embarque.estado)} />
                {embarque.atraso && <Pilula tom="alerta">Atrasado</Pilula>}
                {embarque.avaria && <Pilula tom="perigo">Avaria</Pilula>}
              </span>
              <span className="mt-2.5 block text-[12.5px] text-ink-2">
                {embarque.previsao ? `Previsão: ${formatarDiaDoCalendario(embarque.previsao)}` : "Ainda sem previsão"}
              </span>
              <span className="mt-1 block font-mono text-[10.5px] leading-relaxed break-all text-muted">
                CT-e {embarque.chave_cte}
              </span>
            </button>
          </li>
        ))}
      </ul>
      {recarregar}
    </section>
  );
}

function resumoDosArgs(args: Record<string, unknown>): string | null {
  const partes = Object.values(args).filter((v): v is string | number => typeof v === "string" || typeof v === "number");
  return partes.length ? partes.join(", ") : null;
}

function Bastidores({ passos, desfecho, trabalhando }: { passos: Passo[]; desfecho: Desfecho | null; trabalhando: boolean }) {
  if (passos.length === 0 && !trabalhando) {
    return (
      <Vazio icone={Activity} titulo="Nenhuma mensagem ainda">
        Envie uma mensagem para ver, passo a passo, o que o assistente faz antes de responder.
      </Vazio>
    );
  }
  return (
    <section>
      <Titulo>O caminho da última mensagem</Titulo>
      <ol className="relative">
        {passos.map((passo, indice) => (
          <ItemDoPasso key={passo.id} passo={passo} ultimo={indice === passos.length - 1 && !trabalhando} />
        ))}
        {trabalhando && (
          <li className="flex items-center gap-3 pb-1 text-[12.5px] text-muted">
            <span className="flex size-7 items-center justify-center">
              <Carregando className="size-3.5" rotulo="Processando" />
            </span>
            <span className="texto-brilhante">Processando</span>
          </li>
        )}
      </ol>
      {desfecho && (
        <div className="mt-3 flex items-center justify-between rounded-xl bg-surface px-3.5 py-3 shadow-suave ring-1 ring-line">
          <span className="flex items-center gap-2 text-[12.5px] text-ink-2">
            <Flag aria-hidden className="size-3.5 text-muted" strokeWidth={1.8} /> Desfecho
          </span>
          <Pilula tom={desfecho === "Resolvida" ? "sucesso" : "info"} ponto>
            {desfecho}
          </Pilula>
        </div>
      )}
    </section>
  );
}

function ItemDoPasso({ passo, ultimo }: { passo: Passo; ultimo: boolean }) {
  const ehAcao = passo.tipo === "acao";
  const Icone = ehAcao ? iconeDaAcao(passo.nome) : iconeDoNo(passo.no);
  const rotulo = ehAcao ? acao(passo.nome).rotulo : noDoGrafo(passo.no).rotulo;
  const detalhe = ehAcao ? resumoDosArgs(passo.args) : passo.detalhe;
  const alerta = !ehAcao && passo.alerta;

  return (
    <li className="relative flex animate-surgir gap-3 pb-4">
      {!ultimo && <span aria-hidden className="absolute top-8 bottom-1 left-[13.5px] w-px bg-line" />}
      <span
        className={cx(
          "relative flex size-7 shrink-0 items-center justify-center rounded-lg ring-1 ring-inset",
          alerta
            ? "bg-alerta-soft text-alerta ring-alerta/25"
            : ehAcao
              ? "bg-marca text-faixa ring-marca-line"
              : "bg-surface text-ink-2 ring-line",
        )}
      >
        <Icone aria-hidden className="size-3.5" strokeWidth={1.8} />
      </span>
      <div className="min-w-0 flex-1 pt-[3px]">
        <div className="flex items-baseline justify-between gap-2">
          <p className={cx("text-[13px] font-medium", alerta ? "text-alerta" : "text-ink")}>
            {ehAcao && <span className="sobretitulo mr-1.5 text-[9.5px]">Ação</span>}
            {rotulo}
          </p>
          <time dateTime={passo.em} className="shrink-0 tabular-nums text-[10px] text-muted">
            {formatarHora(passo.em, { segundos: true })}
          </time>
        </div>
        {detalhe && <p className="mt-0.5 tabular-nums text-[11.5px] leading-relaxed break-words text-muted">{detalhe}</p>}
      </div>
    </li>
  );
}
