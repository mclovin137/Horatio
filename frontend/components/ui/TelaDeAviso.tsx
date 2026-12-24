import type { ReactNode } from "react";
import { Logotipo } from "./Marca";

type Props = { titulo: string; children: ReactNode; acao: ReactNode };

/** Página inteira para quando não há o que mostrar: o que houve e por onde seguir. */
export function TelaDeAviso({ titulo, children, acao }: Props) {
  return (
    <main id="conteudo" className="grid min-h-dvh place-items-center px-6 py-12">
      <div className="w-full max-w-[420px]">
        <Logotipo />
        <h1 className="mt-10 text-[28px] leading-tight font-bold tracking-[-0.02em]">{titulo}</h1>
        <p className="mt-3 text-[15px] leading-relaxed text-ink-2">{children}</p>
        <div className="mt-7">{acao}</div>
      </div>
    </main>
  );
}
