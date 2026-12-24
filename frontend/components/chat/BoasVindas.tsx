"use client";

import { BookOpenText, Calculator, Headset, Truck, type LucideIcon } from "lucide-react";
import { Marca } from "@/components/ui/Marca";

type Sugestao = { texto: string; contexto: string; icone: LucideIcon };

const SUGESTOES: Sugestao[] = [
  { texto: "Onde estão os meus embarques?", contexto: "Situação, previsão e ocorrências", icone: Truck },
  { texto: "Quero cotar um frete", contexto: "Origem, destino, peso e valor da carga", icone: Calculator },
  { texto: "Qual o prazo para reclamar de avaria?", contexto: "Regras, prazos e documentos", icone: BookOpenText },
  { texto: "Quero falar com uma pessoa", contexto: "Abrir um chamado para a equipe", icone: Headset },
];

type Props = { aoEscolher: (texto: string) => void };

/** As opções são paradas de uma rota. */
export function BoasVindas({ aoEscolher }: Props) {
  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-5 py-5 sm:px-8 sm:py-8">
      <div className="m-auto w-full max-w-[560px]">
        <Marca tamanho="lg" />
        <div className="relative pl-[64px] sm:pl-[76px]">
          <span
            aria-hidden
            className="absolute top-0 bottom-9 left-[21px] w-1.5 origin-top animate-tracar rounded-b-full bg-faixa"
          />
          <h1 className="pt-3 text-[clamp(26px,4vw,38px)] sm:pt-6 leading-[1.12] font-bold tracking-[-0.025em] text-balance">
            Como podemos ajudar?
          </h1>
          <p className="mt-2 text-[15px] leading-relaxed text-ink-2">
            Rastreie embarques, cote um frete ou tire dúvidas sobre as regras de transporte.
          </p>
          <ul className="mt-3 -ml-3 sm:mt-6">
            {SUGESTOES.map(({ texto, contexto, icone: Icone }) => (
              <li key={texto} className="relative">
                <button
                  type="button"
                  onClick={() => aoEscolher(texto)}
                  className="group w-full rounded-xl py-2.5 pr-2 pl-3 sm:py-3.5 text-left transition-colors hover:bg-surface-2"
                >
                  <span
                    aria-hidden
                    className="absolute top-1/2 -left-[48px] flex sm:-left-[60px] size-10 -translate-y-1/2 items-center justify-center rounded-full border-[3px] border-faixa bg-surface text-marca transition-colors group-hover:bg-marca group-hover:text-marca-texto dark:text-ink"
                  >
                    <Icone className="size-[18px]" strokeWidth={1.9} />
                  </span>
                  <span className="block text-[16px] leading-snug font-semibold text-ink">{texto}</span>
                  <span className="mt-0.5 block text-[13.5px] text-muted">{contexto}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
