"use client";

import Link from "next/link";
import { CloudOff, Headset, MessageSquare, Plus } from "lucide-react";
import type { Conversa } from "@/lib/api";
import { cx } from "@/lib/cx";
import { formatarRelativo, periodoDe, type Periodo } from "@/lib/formatos";
import { statusDaConversa } from "@/lib/rotulos";
import { Botao } from "@/components/ui/Botao";
import { Logotipo } from "@/components/ui/Marca";
import { Ponto } from "@/components/ui/Pilula";
import { Esqueleto, Vazio } from "@/components/ui/Vazio";

type Props = {
  conversas: Conversa[] | null;
  /** A lista não carregou; com uma lista antiga na tela, ela continua valendo. */
  falhou: boolean;
  aoTentarDeNovo: () => void;
  ativaId: string | null;
  aoSelecionar: (id: string) => void;
  aoNova: () => void;
  /** A conta do Ariel desta sessão. */
  email: string | null;
  /** Só a equipe vê o atalho da central. */
  daEquipe: boolean;
};

const PERIODOS: Periodo[] = ["Hoje", "Últimos 7 dias", "Anteriores"];

function agrupar(conversas: Conversa[]) {
  const agora = new Date();
  return PERIODOS.map((periodo) => ({
    periodo,
    conversas: conversas.filter((c) => periodoDe(c.atualizada_em, agora) === periodo),
  })).filter((grupo) => grupo.conversas.length > 0);
}

export function BarraLateral({ conversas, falhou, aoTentarDeNovo, ativaId, aoSelecionar, aoNova, email, daEquipe }: Props) {
  return (
    <nav aria-label="Conversas" className="flex h-full w-full flex-col bg-canvas">
      <div className="flex h-14 shrink-0 items-center px-4">
        <Logotipo />
      </div>

      <div className="px-3 pt-1 pb-2">
        <Botao variante="secundario" icone={Plus} className="w-full justify-start" onClick={aoNova}>
          Nova conversa
        </Botao>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-4">
        {conversas === null && falhou ? (
          <Vazio icone={CloudOff} titulo="As conversas não carregaram" className="py-12">
            <p>Confira a conexão.</p>
            <Botao variante="secundario" tamanho="sm" className="mt-3" onClick={aoTentarDeNovo}>
              Tentar de novo
            </Botao>
          </Vazio>
        ) : conversas === null ? (
          <div className="space-y-3 px-3 pt-5" role="status" aria-label="Carregando conversas">
            {[72, 56, 64, 48].map((largura) => (
              <Esqueleto key={largura} className="h-4" style={{ width: `${largura}%` }} />
            ))}
          </div>
        ) : conversas.length === 0 ? (
          <Vazio icone={MessageSquare} titulo="Nenhuma conversa ainda" className="py-12">
            Suas conversas com o suporte aparecem aqui.
          </Vazio>
        ) : (
          agrupar(conversas).map((grupo) => (
            <section key={grupo.periodo} className="pt-4">
              <h2 className="sobretitulo px-3 pb-1.5">{grupo.periodo}</h2>
              <ul className="space-y-px">
                {grupo.conversas.map((conversa) => (
                  <ItemDeConversa
                    key={conversa.id}
                    conversa={conversa}
                    ativa={conversa.id === ativaId}
                    aoSelecionar={aoSelecionar}
                  />
                ))}
              </ul>
            </section>
          ))
        )}
      </div>

      <div className="shrink-0 space-y-1 border-t border-line p-3">
        {daEquipe && (
          <Link
            href="/atendente"
            className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-[13px] text-ink-2 transition-colors hover:bg-canvas-2 hover:text-ink"
          >
            <Headset aria-hidden className="size-4 text-muted" strokeWidth={1.7} />
            Central do atendente
          </Link>
        )}
        <p className="truncate px-2.5 py-1.5 text-[12px] text-muted" title={email ?? undefined}>
          {email ?? "\u00a0"}
        </p>
      </div>
    </nav>
  );
}

function ItemDeConversa({
  conversa,
  ativa,
  aoSelecionar,
}: {
  conversa: Conversa;
  ativa: boolean;
  aoSelecionar: (id: string) => void;
}) {
  const status = statusDaConversa(conversa.status);
  return (
    <li>
      <button
        type="button"
        onClick={() => aoSelecionar(conversa.id)}
        aria-current={ativa ? "page" : undefined}
        title={status.rotulo}
        className={cx(
          "relative flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left transition-colors",
          ativa ? "bg-surface shadow-suave ring-1 ring-line" : "hover:bg-canvas-2",
        )}
      >
        {ativa && <span aria-hidden className="absolute inset-y-2 left-0 w-1 rounded-r-full bg-faixa" />}
        <Ponto tom={status.tom} />
        <span className={cx("min-w-0 flex-1 truncate text-[13.5px]", ativa ? "text-ink" : "text-ink-2")}>
          {conversa.titulo || "Nova conversa"}
        </span>
        <time dateTime={conversa.atualizada_em} className="shrink-0 tabular-nums text-[10.5px] text-muted">
          {formatarRelativo(conversa.atualizada_em)}
        </time>
      </button>
    </li>
  );
}
