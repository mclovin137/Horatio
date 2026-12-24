import type { Chamado } from "@/lib/api";
import { cx } from "@/lib/cx";
import { formatarRelativo } from "@/lib/formatos";
import { Esqueleto } from "@/components/ui/Vazio";

type Indicador = { rotulo: string; valor: string; detalhe: string; destaque?: "alerta" | "perigo" };

const UM_DIA_MS = 86_400_000;

function calcular(chamados: Chamado[]): Indicador[] {
  const abertos = chamados.filter((c) => c.status === "aberto");
  const altas = abertos.filter((c) => c.prioridade === "alta").length;
  const avarias = abertos.filter((c) => c.categoria === "avaria").length;
  const recentes = chamados.filter((c) => c.resolvido_em && Date.now() - Date.parse(c.resolvido_em) < UM_DIA_MS).length;
  const espera = abertos.map((c) => c.criado_em).sort()[0];

  return [
    {
      rotulo: "Abertos",
      valor: String(abertos.length),
      detalhe: espera ? `o mais antigo, ${formatarRelativo(espera)}` : "Ninguém esperando",
      destaque: espera ? "alerta" : undefined,
    },
    {
      rotulo: "Alta prioridade",
      valor: String(altas),
      detalhe: altas ? "Chamados pedindo atenção" : "Nada urgente",
      destaque: altas ? "perigo" : undefined,
    },
    {
      rotulo: "Avarias",
      valor: String(avarias),
      detalhe: avarias ? "Têm prazo para registro" : "Nenhuma em aberto",
      destaque: avarias ? "alerta" : undefined,
    },
    { rotulo: "Resolvidos", valor: String(recentes), detalhe: "nas últimas 24 h" },
  ];
}

type Props = { chamados: Chamado[] | null };

export function Indicadores({ chamados }: Props) {
  const indicadores = chamados === null ? null : calcular(chamados);

  return (
    <dl className="grid grid-cols-2 overflow-hidden rounded-2xl bg-surface shadow-suave ring-1 ring-line lg:grid-cols-4">
      {(indicadores ?? Array.from({ length: 4 }, () => null)).map((indicador, indice) => (
        <div
          key={indicador?.rotulo ?? indice}
          className={cx(
            "relative p-5 sm:p-6",
            indice % 2 === 1 && "border-l border-line",
            indice >= 2 && "border-t border-line lg:border-t-0",
            indice === 2 && "lg:border-l",
          )}
        >
          {indicador ? (
            <>
              <dt className="sobretitulo flex items-center gap-2">
                {indicador.destaque && (
                  <span
                    aria-hidden
                    className={cx("size-1.5 rounded-full", indicador.destaque === "alerta" ? "bg-alerta" : "bg-perigo")}
                  />
                )}
                {indicador.rotulo}
              </dt>
              <dd className="mt-3 font-display text-[34px] leading-none font-semibold tracking-[-0.035em] tabular-nums">{indicador.valor}</dd>
              <dd className="mt-2 text-[12.5px] leading-snug text-muted">{indicador.detalhe}</dd>
            </>
          ) : (
            <div className="space-y-3">
              <Esqueleto className="h-3 w-24" />
              <Esqueleto className="h-9 w-14" />
              <Esqueleto className="h-3 w-32" />
            </div>
          )}
        </div>
      ))}
    </dl>
  );
}
