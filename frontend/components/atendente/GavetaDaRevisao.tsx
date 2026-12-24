"use client";

import { X } from "lucide-react";
import { useId, useState, type FormEvent, type ReactNode } from "react";
import {
  julgarResposta,
  lerRevisao,
  listarDocumentos,
  type DetalheDaRevisao,
  type Julgamento,
} from "@/lib/api";
import { cx } from "@/lib/cx";
import { acao } from "@/lib/rotulos";
import { useRecurso } from "@/hooks/useRecurso";
import { MensagemDoAssistente, MensagemDoCliente } from "@/components/chat/Mensagens";
import { Botao, BotaoDeIcone } from "@/components/ui/Botao";
import { Gaveta } from "@/components/ui/Gaveta";
import { Esqueleto } from "@/components/ui/Vazio";
import { Sinais } from "./Revisao";

type Props = {
  mensagemId: string | null;
  aoFechar: () => void;
  aoJulgar: (mensagem: string) => void;
  aoErro: (erro: unknown) => void;
};

const CAMPO =
  "mt-1.5 w-full rounded-xl bg-surface-2 px-3 text-base font-normal text-ink ring-1 ring-line outline-none ring-inset focus:bg-surface focus:ring-[1.5px] focus:ring-ink/40 sm:text-[13.5px]";

export function GavetaDaRevisao({ mensagemId, aoFechar, aoJulgar, aoErro }: Props) {
  const detalhe = useRecurso(mensagemId && `revisao:${mensagemId}`, () => lerRevisao(mensagemId ?? ""), { aoErro });

  return (
    <Gaveta aberta={mensagemId !== null} aoFechar={aoFechar} rotulo="Revisar resposta" largura="max-w-2xl">
      <div className="flex shrink-0 items-start justify-between gap-4 border-b border-line px-6 py-5">
        <div>
          <h2 className="text-[17px] font-semibold tracking-[-0.01em]">Revisar resposta</h2>
          {detalhe.dados && (
            <div className="mt-2.5 flex flex-wrap gap-2">
              <Sinais item={detalhe.dados.item} />
            </div>
          )}
        </div>
        <BotaoDeIcone icone={X} rotulo="Fechar" tamanho="sm" className="-mt-1 -mr-2" onClick={aoFechar} />
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-6">
        {detalhe.dados ? (
          <Conteudo detalhe={detalhe.dados} aoJulgar={aoJulgar} aoErro={aoErro} />
        ) : (
          <div className="space-y-5">
            <Esqueleto className="ml-auto h-10 w-2/3 rounded-[20px]" />
            <Esqueleto className="h-16 w-5/6" />
          </div>
        )}
      </div>
    </Gaveta>
  );
}

type PropsDoConteudo = Pick<Props, "aoJulgar" | "aoErro"> & { detalhe: DetalheDaRevisao };

function Conteudo({ detalhe, aoJulgar, aoErro }: PropsDoConteudo) {
  const { item, conversa } = detalhe;
  const [veredito, setVeredito] = useState<"aprovada" | "reprovada" | null>(null);
  const [critica, setCritica] = useState("");
  const [pergunta, setPergunta] = useState(detalhe.pergunta_sugerida);
  const [resposta, setResposta] = useState(detalhe.resposta_sugerida);
  const [documento, setDocumento] = useState("");
  const [certa, setCerta] = useState("");
  const [conferido, setConferido] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const documentos = useRecurso("documentos", listarDocumentos, { aoErro });

  const completo =
    veredito !== null &&
    [critica, pergunta, resposta].every((texto) => texto.trim()) &&
    Boolean(documento) === Boolean(certa.trim()) &&
    conferido;

  async function gravar(julgamento: Julgamento, mensagem: string) {
    setEnviando(true);
    try {
      await julgarResposta(item.mensagem_id, julgamento);
      aoJulgar(mensagem);
    } catch (erro) {
      aoErro(erro);
      setEnviando(false);
    }
  }

  function aoEnviar(evento: FormEvent) {
    evento.preventDefault();
    if (!completo || !veredito) return;
    void gravar(
      {
        veredito,
        pergunta,
        resposta,
        critica,
        documento: documento || null,
        resposta_certa: certa.trim() || null,
        sem_dado_pessoal: conferido,
      },
      "Resposta revisada. Ela já pode ser exportada como caso de teste.",
    );
  }

  return (
    <>
      <ol className="flex flex-col gap-6" aria-label="Conversa até a resposta">
        {conversa.map((mensagem) =>
          mensagem.papel === "cliente" ? (
            <MensagemDoCliente key={mensagem.id} mensagem={mensagem} />
          ) : (
            <MensagemDoAssistente key={mensagem.id} mensagem={mensagem} />
          ),
        )}
      </ol>
      {item.segurada && (
        <div className="mt-5 text-[13px] leading-relaxed text-ink-2">
          <p>
            {detalhe.reprovada
              ? "O Cliente recebeu o texto fixo acima. O que o chatbot tinha escrito, e a conferência reprovou:"
              : "O Cliente recebeu o texto fixo acima. O que o chatbot tinha escrito não ficou guardado."}
          </p>
          {detalhe.reprovada && (
            <blockquote className="mt-2 rounded-xl bg-surface-2 p-4 whitespace-pre-wrap text-ink ring-1 ring-line ring-inset">
              {detalhe.reprovada}
            </blockquote>
          )}
        </div>
      )}
      <ComoRespondeu detalhe={detalhe} />

      <form onSubmit={aoEnviar} className="mt-7 space-y-5 border-t border-line pt-6">
        <fieldset disabled={enviando}>
          <legend className="text-[13px] font-medium text-ink">Esta resposta serve para o Cliente?</legend>
          <div className="mt-2 grid grid-cols-2 gap-2">
            {(["aprovada", "reprovada"] as const).map((valor) => (
              <label
                key={valor}
                className={cx(
                  "flex min-h-11 cursor-pointer items-center gap-2.5 rounded-xl px-3.5 text-[13.5px] ring-1 ring-inset has-focus-visible:outline-2 has-focus-visible:outline-offset-2",
                  veredito === valor ? "bg-canvas-2 font-medium ring-ink" : "ring-line hover:bg-surface-2",
                )}
              >
                <input
                  type="radio"
                  name="veredito"
                  checked={veredito === valor}
                  onChange={() => setVeredito(valor)}
                  className="accent-ink"
                />
                {valor === "aprovada" ? "Sim, está certa" : "Não, está errada"}
              </label>
            ))}
          </div>
        </fieldset>

        <Texto rotulo="Por quê" valor={critica} aoMudar={setCritica} linhas={2} desativado={enviando} />
        <Texto rotulo="Pergunta do caso de teste" valor={pergunta} aoMudar={setPergunta} linhas={2} desativado={enviando}>
          Escreva de um jeito que se entenda sem o resto da conversa.
        </Texto>
        <Texto rotulo="Resposta do chatbot" valor={resposta} aoMudar={setResposta} linhas={4} desativado={enviando} />

        <fieldset disabled={enviando} className="space-y-4 rounded-2xl bg-surface-2 p-4 ring-1 ring-line ring-inset">
          <legend className="sr-only">Resposta certa, opcional</legend>
          <label className="block text-[12.5px] font-medium text-ink-2">
            Documento que responde à pergunta (opcional)
            <select
              value={documento}
              onChange={(evento) => setDocumento(evento.target.value)}
              className={cx(CAMPO, "h-11 bg-surface")}
            >
              <option value="">Nenhum</option>
              {documentos.dados?.map(({ nome, titulo }) => (
                <option key={nome} value={nome}>
                  {titulo || nome}
                </option>
              ))}
            </select>
          </label>
          {documento && (
            <Texto rotulo="Resposta certa, segundo o documento" valor={certa} aoMudar={setCerta} linhas={3} desativado={enviando}>
              Com o documento e a resposta certa, a pergunta também vira um caso da busca.
            </Texto>
          )}
        </fieldset>

        <label className="flex cursor-pointer items-start gap-3 text-[13.5px] leading-relaxed">
          <input
            type="checkbox"
            checked={conferido}
            disabled={enviando}
            onChange={(evento) => setConferido(evento.target.checked)}
            className="mt-1 size-4 shrink-0 accent-ink"
          />
          Conferi os textos: não há nome, contato nem detalhe que identifique alguém.
        </label>

        <div className="flex flex-wrap justify-end gap-2">
          <Botao
            variante="fantasma"
            disabled={enviando}
            onClick={() => void gravar({ veredito: "descartada" }, "Resposta descartada. Nenhum texto foi guardado.")}
          >
            Descartar
          </Botao>
          <Botao type="submit" carregando={enviando} disabled={!completo}>
            Guardar revisão
          </Botao>
        </div>
      </form>
    </>
  );
}

const RESUMO = "cursor-pointer text-[13px] font-medium text-ink-2 hover:text-ink";
const CAIXA = "rounded-xl bg-surface-2 p-3.5 text-[12.5px] leading-relaxed ring-1 ring-line ring-inset";

const segundos = (ms: number) => `${(ms / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} s`;

/** O que o modelo recebeu para escrever a resposta: trechos, ferramentas, custo e versões. */
function ComoRespondeu({ detalhe: { trechos, chamadas, medidas } }: { detalhe: DetalheDaRevisao }) {
  const numeros = [
    `${segundos(medidas.duracao_ms)} no total`,
    medidas.primeiro_token_ms !== null && `${segundos(medidas.primeiro_token_ms)} até o primeiro texto`,
    medidas.tokens_entrada !== null && `${medidas.tokens_entrada} tokens lidos`,
    medidas.tokens_saida !== null && `${medidas.tokens_saida} escritos`,
  ].filter(Boolean);

  return (
    <section aria-label="Como a resposta foi feita" className="mt-6 space-y-3">
      <p className="text-[12.5px] text-muted tabular-nums">{numeros.join(", ")}</p>
      {trechos.length > 0 && (
        <details>
          <summary className={RESUMO}>Trechos recuperados ({trechos.length})</summary>
          <ul className="mt-2 space-y-2">
            {trechos.map(({ documento, indice, texto, nota }) => (
              <li key={`${documento}#${indice}`} className={CAIXA}>
                <span className="flex items-baseline justify-between gap-3 font-mono text-[11.5px] text-muted">
                  <span className="break-all">
                    {documento}#{indice}
                  </span>
                  {nota !== null && <span className="tabular-nums">{nota.toFixed(2).replace(".", ",")}</span>}
                </span>
                <span className="mt-1.5 block whitespace-pre-wrap">{texto}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      {chamadas.length > 0 && (
        <details>
          <summary className={RESUMO}>Ferramentas chamadas ({chamadas.length})</summary>
          <ul className="mt-2 space-y-2">
            {chamadas.map(({ nome, args, resultado }, i) => (
              <li key={i} className={CAIXA}>
                <span className="font-medium">{acao(nome).rotulo}</span>
                <code className="mt-1 block font-mono text-[11.5px] break-all text-muted">{JSON.stringify(args)}</code>
                <span className="mt-1.5 block whitespace-pre-wrap">{resultado}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
      <details>
        <summary className={RESUMO}>Versões</summary>
        <dl className={cx(CAIXA, "mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 font-mono text-[11.5px]")}>
          {Object.entries(medidas.versoes).map(([nome, versao]) => (
            <div key={nome} className="contents">
              <dt className="text-muted">{nome}</dt>
              <dd className="break-all">{versao}</dd>
            </div>
          ))}
        </dl>
      </details>
    </section>
  );
}

type PropsDoTexto = {
  rotulo: string;
  valor: string;
  aoMudar: (valor: string) => void;
  linhas: number;
  desativado: boolean;
  children?: ReactNode;
};

function Texto({ rotulo, valor, aoMudar, linhas, desativado, children }: PropsDoTexto) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="block text-[12.5px] font-medium text-ink-2">
        {rotulo}
      </label>
      <textarea
        id={id}
        value={valor}
        rows={linhas}
        maxLength={4000}
        disabled={desativado}
        aria-describedby={children ? `${id}-ajuda` : undefined}
        onChange={(evento) => aoMudar(evento.target.value)}
        className={cx(CAMPO, "resize-y py-2.5 leading-relaxed [font-feature-settings:'ccmp'_0,'liga'_0,'calt'_0]")}
      />
      {children && (
        <p id={`${id}-ajuda`} className="mt-1.5 text-[12px] text-muted">
          {children}
        </p>
      )}
    </div>
  );
}
