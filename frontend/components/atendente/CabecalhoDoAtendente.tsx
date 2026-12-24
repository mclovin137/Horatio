import Link from "next/link";
import { Activity, MessageSquare } from "lucide-react";
import { cx } from "@/lib/cx";
import { BotaoSair } from "@/components/acesso/BotaoSair";
import { estiloDeBotao } from "@/components/ui/Botao";
import { Logotipo } from "@/components/ui/Marca";
import { Ponto } from "@/components/ui/Pilula";

const PAGINAS = [
  { href: "/atendente", rotulo: "Central" },
  { href: "/atendente/revisao", rotulo: "Revisão" },
] as const;

type Props = {
  atual: (typeof PAGINAS)[number]["href"];
  semConexao: boolean;
  segundosEntreAtualizacoes: number;
};

/** O topo das telas do Atendente: onde ele está e se os dados estão chegando. */
export function CabecalhoDoAtendente({ atual, semConexao, segundosEntreAtualizacoes }: Props) {
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-canvas/85 backdrop-blur-md">
      <div className="mx-auto flex h-14 max-w-[1320px] items-center gap-1 px-3 sm:gap-4 sm:px-5">
        <span className="hidden sm:block">
          <Logotipo />
        </span>
        <span aria-hidden className="hidden h-5 w-px bg-line sm:block" />
        <nav aria-label="Telas do Atendente" className="flex sm:gap-1">
          {PAGINAS.map(({ href, rotulo }) => (
            <Link
              key={href}
              href={href}
              aria-current={href === atual ? "page" : undefined}
              className={cx(
                "rounded-lg px-1.5 py-1.5 text-[13.5px] transition-colors sm:px-2.5",
                href === atual ? "bg-canvas-2 font-medium text-ink" : "text-ink-2 hover:bg-canvas-2 hover:text-ink",
              )}
            >
              {rotulo}
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex items-center sm:gap-1.5">
          <span
            className="sobretitulo mr-2 hidden items-center gap-2 md:flex"
            title={`Atualiza a cada ${segundosEntreAtualizacoes} segundos`}
          >
            <Ponto tom={semConexao ? "perigo" : "sucesso"} pulsando={!semConexao} />
            {semConexao ? "Sem conexão" : "Ao vivo"}
          </span>
          <Link href="/avaliacao" aria-label="Avaliação" className={cx(estiloDeBotao("fantasma", "sm"), "max-sm:px-2.5")}>
            <Activity aria-hidden className="size-4" strokeWidth={1.8} />
            <span className="hidden sm:inline">Avaliação</span>
          </Link>
          <Link href="/" aria-label="Abrir o chat" className={cx(estiloDeBotao("fantasma", "sm"), "max-sm:px-2.5")}>
            <MessageSquare aria-hidden className="size-4" strokeWidth={1.8} />
            <span className="hidden sm:inline">Abrir o chat</span>
          </Link>
          <BotaoSair className="max-sm:px-2.5" />
        </div>
      </div>
    </header>
  );
}
