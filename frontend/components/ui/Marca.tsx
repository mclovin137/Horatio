import { cx } from "@/lib/cx";
import { MARCA } from "@/lib/marca";

const TAMANHOS = { xs: "size-6", sm: "size-7", md: "size-9", lg: "size-12" };

/** O símbolo: um H em que a travessa é a rota, com o destino na ponta. */
export function Marca({ tamanho = "md", className }: { tamanho?: keyof typeof TAMANHOS; className?: string }) {
  return (
    <span
      aria-hidden
      className={cx(
        "inline-flex shrink-0 items-center justify-center rounded-[30%] bg-marca ring-1 ring-marca-line ring-inset",
        TAMANHOS[tamanho],
        className,
      )}
    >
      <svg viewBox="0 0 24 24" className="size-[58%]" fill="none">
        <path d="M6 5v14M6 13.5h5.5a6 6 0 0 0 6-6M17.5 14v5" stroke="var(--faixa)" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
        <circle cx="17.5" cy="5" r="2.4" fill="var(--faixa)" />
      </svg>
    </span>
  );
}

/** Símbolo e nome, para cabeçalhos. */
export function Logotipo({ subtitulo, claro = false }: { subtitulo?: string; claro?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <Marca tamanho="sm" />
      <span className="flex items-baseline gap-2">
        <span className={cx("font-display text-[19px] leading-none font-semibold tracking-[-0.03em]", claro ? "text-marca-texto" : "text-ink")}>
          {MARCA.nome}
        </span>
        {subtitulo && <span className="sobretitulo">{subtitulo}</span>}
      </span>
    </span>
  );
}
