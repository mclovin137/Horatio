"use client";

import { useCallback, useRef, useState } from "react";
import { listarChamados, mensagemDeErro, sessaoRecusada } from "@/lib/api";
import { formatarHoje } from "@/lib/formatos";
import { useRecurso } from "@/hooks/useRecurso";
import { Aviso } from "@/components/ui/Aviso";
import { NotificacaoFlutuante, type Notificacao } from "@/components/ui/Notificacao";
import { CabecalhoDoAtendente } from "./CabecalhoDoAtendente";
import { EditorDeMemoria } from "./EditorDeMemoria";
import { Indicadores } from "./Indicadores";
import { Chamados } from "./Chamados";

const SONDAGEM_MS = 5000;

export function Central() {
  const [notificacao, setNotificacao] = useState<Notificacao | null>(null);
  const sequencia = useRef(0);

  const notificar = useCallback((tom: Notificacao["tom"], texto: string) => {
    sequencia.current += 1;
    setNotificacao({ id: sequencia.current, tom, texto });
  }, []);
  const fecharNotificacao = useCallback(() => setNotificacao(null), []);

  // Falhas da sondagem ficam visíveis na faixa de aviso. A sessão recusada (401) já leva à
  // tela de entrada pelo `requisitar`, então não vira notificação.
  const aoFalharAcao = useCallback(
    (erro: unknown) => {
      if (!sessaoRecusada(erro)) notificar("perigo", mensagemDeErro(erro));
    },
    [notificar],
  );

  const chamados = useRecurso("chamados", listarChamados, { intervaloMs: SONDAGEM_MS });

  const recarregarChamados = chamados.recarregar;
  const aoResponder = useCallback(() => {
    notificar("sucesso", "Resposta enviada. O chamado foi resolvido.");
    void recarregarChamados();
  }, [notificar, recarregarChamados]);

  const erroDaSondagem = chamados.erro;

  return (
    <div className="min-h-dvh">
      <CabecalhoDoAtendente
        atual="/atendente"
        semConexao={erroDaSondagem !== null}
        segundosEntreAtualizacoes={SONDAGEM_MS / 1000}
      />

      <main id="conteudo" className="mx-auto max-w-[1320px] px-5 pb-20">
        <div className="animate-surgir pt-10 pb-8">
          <p className="sobretitulo">{formatarHoje()}</p>
          <h1 className="mt-2 font-display text-[clamp(30px,3.4vw,40px)] leading-[1.05] font-semibold tracking-[-0.035em]">
            Central do atendente
          </h1>
        </div>

        {erroDaSondagem !== null && (
          <Aviso className="mb-6">Não foi possível atualizar agora. {mensagemDeErro(erroDaSondagem)}</Aviso>
        )}

        <div className="animate-surgir [animation-delay:60ms]">
          <Indicadores chamados={chamados.dados} />
        </div>

        <div className="mt-10 grid gap-10 xl:grid-cols-[minmax(0,1fr)_380px]">
          <div className="min-w-0 animate-surgir space-y-12 [animation-delay:120ms]">
            <Chamados chamados={chamados.dados} aoResponder={aoResponder} aoErro={aoFalharAcao} />
          </div>
          <aside className="animate-surgir [animation-delay:180ms] xl:sticky xl:top-20 xl:self-start">
            <EditorDeMemoria aoSalvar={(mensagem) => notificar("sucesso", mensagem)} aoErro={aoFalharAcao} />
          </aside>
        </div>
      </main>

      <NotificacaoFlutuante notificacao={notificacao} aoFechar={fecharNotificacao} />
    </div>
  );
}
