"use client";

import { CheckCheck, ChevronRight } from "lucide-react";
import { useCallback, useRef, useState } from "react";
import {
  lerQualidade,
  listarRevisoes,
  mensagemDeErro,
  sessaoRecusada,
  type ItemDaRevisao,
  type Qualidade,
} from "@/lib/api";
import { formatarRelativo } from "@/lib/formatos";
import { motivoDoGuardrail } from "@/lib/rotulos";
import { useRecurso } from "@/hooks/useRecurso";
import { Aviso } from "@/components/ui/Aviso";
import { CabecalhoDeSecao } from "@/components/ui/CabecalhoDeSecao";
import { NotificacaoFlutuante, type Notificacao } from "@/components/ui/Notificacao";
import { Pilula } from "@/components/ui/Pilula";
import { Segmentos } from "@/components/ui/Segmentos";
import { Esqueleto, Vazio } from "@/components/ui/Vazio";
import { CabecalhoDoAtendente } from "./CabecalhoDoAtendente";
import { GavetaDaRevisao } from "./GavetaDaRevisao";

const SONDAGEM_MS = 10_000;

/** O chatbot em uso: os números e as respostas que uma pessoa precisa julgar. */
export function Revisao() {
  const [filtro, setFiltro] = useState<"sinais" | "todas">("sinais");
  const [abertaId, setAbertaId] = useState<string | null>(null);
  const [notificacao, setNotificacao] = useState<Notificacao | null>(null);
  const sequencia = useRef(0);
  const notificar = useCallback((tom: Notificacao["tom"], texto: string) => {
    sequencia.current += 1;
    setNotificacao({ id: sequencia.current, tom, texto });
  }, []);

  const qualidade = useRecurso("qualidade", lerQualidade, { intervaloMs: SONDAGEM_MS });
  const fila = useRecurso(`revisoes:${filtro}`, () => listarRevisoes(filtro === "todas"), { intervaloMs: SONDAGEM_MS });
  const erro = fila.erro ?? qualidade.erro;

  const aoFalhar = useCallback(
    (falha: unknown) => {
      if (!sessaoRecusada(falha)) notificar("perigo", mensagemDeErro(falha));
    },
    [notificar],
  );

  function aoJulgar(mensagem: string) {
    setAbertaId(null);
    notificar("sucesso", mensagem);
    void fila.recarregar();
    void qualidade.recarregar();
  }

  return (
    <div className="min-h-dvh">
      <CabecalhoDoAtendente
        atual="/atendente/revisao"
        semConexao={erro !== null}
        segundosEntreAtualizacoes={SONDAGEM_MS / 1000}
      />
      <main id="conteudo" className="mx-auto max-w-[1080px] px-5 pb-20">
        <div className="animate-surgir pt-10 pb-8">
          <h1 className="font-display text-[clamp(30px,3.4vw,40px)] leading-[1.05] font-semibold tracking-[-0.035em]">
            Revisão das respostas
          </h1>
          <p className="mt-2 text-[13.5px] text-ink-2">
            {qualidade.dados ? `Últimos ${qualidade.dados.dias} dias` : "Carregando"}
          </p>
        </div>

        {erro !== null && (
          <Aviso className="mb-6">Não foi possível atualizar agora. {mensagemDeErro(erro)}</Aviso>
        )}
        {qualidade.dados?.coletando === false && (
          <Aviso className="mb-6">
            A coleta está desligada: respostas novas não aparecem aqui. Para ligar, use COLETA_DE_EVALS=true.
          </Aviso>
        )}

        <Numeros qualidade={qualidade.dados} />

        <section aria-labelledby="titulo-fila" className="mt-12">
          <CabecalhoDeSecao
            id="titulo-fila"
            titulo="Para revisar"
            descricao="Respostas que o Cliente disse que não ajudaram, que a conferência reprovou ou que saíram sem nenhum trecho da base. As que você julga viram casos de teste."
            contagem={qualidade.dados?.para_revisar}
          >
            <Segmentos
              rotulo="Quais respostas mostrar"
              valor={filtro}
              aoMudar={setFiltro}
              opcoes={[
                { valor: "sinais", rotulo: "Com sinal" },
                { valor: "todas", rotulo: "Todas" },
              ]}
            />
          </CabecalhoDeSecao>
          <div className="overflow-hidden rounded-2xl bg-surface shadow-suave ring-1 ring-line">
            {fila.dados === null ? (
              <div className="space-y-4 p-5">
                <Esqueleto className="h-4 w-3/4" />
                <Esqueleto className="h-4 w-1/2" />
              </div>
            ) : fila.dados.length === 0 ? (
              <Vazio icone={CheckCheck} titulo="Nada para revisar">
                Uma resposta entra aqui quando dá algum sinal de problema.
              </Vazio>
            ) : (
              <ul className="divide-y divide-line">
                {fila.dados.map((item) => (
                  <li key={item.mensagem_id}>
                    <button
                      type="button"
                      onClick={() => setAbertaId(item.mensagem_id)}
                      className="group flex w-full items-center gap-4 px-5 py-4 text-left transition-colors hover:bg-surface-2 focus-visible:-outline-offset-2"
                    >
                      <span className="min-w-0 flex-1">
                        <span className="line-clamp-2 text-[14.5px] leading-snug">{item.pergunta}</span>
                        <span className="mt-2 flex flex-wrap items-center gap-2">
                          <Sinais item={item} />
                          <time dateTime={item.criado_em} className="text-[11.5px] text-muted tabular-nums">
                            {formatarRelativo(item.criado_em)}
                          </time>
                        </span>
                      </span>
                      <ChevronRight aria-hidden className="size-4 shrink-0 text-muted group-hover:text-ink" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>
      </main>

      <GavetaDaRevisao
        key={abertaId}
        mensagemId={abertaId}
        aoFechar={() => setAbertaId(null)}
        aoJulgar={aoJulgar}
        aoErro={aoFalhar}
      />
      <NotificacaoFlutuante notificacao={notificacao} aoFechar={() => setNotificacao(null)} />
    </div>
  );
}

/** Por que a resposta está na fila. */
export function Sinais({ item }: { item: ItemDaRevisao }) {
  const motivo = item.motivo_da_reprovacao && motivoDoGuardrail(item.motivo_da_reprovacao);
  return (
    <>
      {item.nota_ruim && <Pilula tom="perigo">Não ajudou</Pilula>}
      {item.segurada ? (
        <Pilula tom="alerta">Não enviada: {motivo}</Pilula>
      ) : (
        item.reprovacoes > 0 && <Pilula tom="alerta">Corrigida: {motivo}</Pilula>
      )}
      {item.barrada && <Pilula tom="alerta">Mensagem barrada: {motivoDoGuardrail(item.barrada)}</Pilula>}
      {item.sem_trecho && <Pilula tom="info">Nenhum trecho encontrado</Pilula>}
    </>
  );
}

const emSegundos = (ms: number | null) =>
  ms === null ? "-" : `${(ms / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} s`;

function porcento(parte: number, total: number): string {
  return total === 0 ? "-" : `${Math.round((100 * parte) / total)}%`;
}

function calcular(q: Qualidade) {
  const buscas = q.buscas + q.acertos_do_cache;
  return [
    { rotulo: "Respostas", valor: q.respostas, detalhe: `${q.erros} com erro, sem resposta` },
    { rotulo: "Ajudaram", valor: porcento(q.ajudaram, q.com_nota), detalhe: `${q.com_nota} com nota` },
    { rotulo: "Reprovadas na conferência", valor: q.reprovadas, detalhe: `${q.seguradas} não enviadas ao Cliente` },
    { rotulo: "Mensagens barradas", valor: q.barradas, detalhe: "manipulação ou fora de escopo" },
    {
      rotulo: "Primeiro texto na tela",
      valor: emSegundos(q.p95_primeiro_token_ms),
      detalhe: "95% das respostas em até este tempo",
    },
    {
      rotulo: "Tokens",
      valor: (q.tokens_entrada + q.tokens_saida).toLocaleString("pt-BR"),
      detalhe: `${q.tokens_saida.toLocaleString("pt-BR")} escritos pelo modelo`,
    },
    { rotulo: "Tempo de resposta", valor: emSegundos(q.mediana_ms), detalhe: `95% em até ${emSegundos(q.p95_ms)}` },
    { rotulo: "Buscas evitadas", valor: porcento(q.acertos_do_cache, buscas), detalhe: `${q.acertos_do_cache} de ${buscas}, pelo cache` },
  ];
}

function Numeros({ qualidade }: { qualidade: Qualidade | null }) {
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl bg-line shadow-suave ring-1 ring-line md:grid-cols-4">
      {(qualidade ? calcular(qualidade) : Array.from({ length: 8 }, () => null)).map((numero, indice) => (
        <div key={numero?.rotulo ?? indice} className="bg-surface p-5">
          {numero ? (
            <>
              <dt className="sobretitulo">{numero.rotulo}</dt>
              <dd className="mt-2.5 font-display text-[28px] leading-none font-semibold tracking-[-0.03em] tabular-nums">
                {numero.valor}
              </dd>
              <dd className="mt-2 text-[12.5px] leading-snug text-muted">{numero.detalhe}</dd>
            </>
          ) : (
            <div className="space-y-3">
              <Esqueleto className="h-3 w-24" />
              <Esqueleto className="h-7 w-14" />
            </div>
          )}
        </div>
      ))}
    </dl>
  );
}
