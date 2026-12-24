"use client";

import { useRef, useState } from "react";
import { listarEmbarques, mensagemDeErro, type Conversa, type Embarque } from "@/lib/api";
import { useConversa } from "@/hooks/useConversa";
import { useRecurso } from "@/hooks/useRecurso";
import { Aviso } from "@/components/ui/Aviso";
import { BoasVindas } from "./BoasVindas";
import { Cabecalho } from "./Cabecalho";
import { Compositor } from "./Compositor";
import { ListaDeMensagens } from "./ListaDeMensagens";
import { PainelDeContexto, type EstadoDoPainel } from "./PainelDeContexto";

type Props = {
  daEquipe: boolean;
  /** Null na tela de boas-vindas: a Conversa nasce com a primeira mensagem. */
  conversaId: string | null;
  conversa: Conversa | null;
  mensagemInicial?: string;
  painel: EstadoDoPainel;
  aoComecar: (texto: string) => Promise<void>;
  aoAtualizar: () => void;
  aoAbrirMenu: () => void;
};

/**
 * Uma Conversa aberta: cabeçalho, mensagens, compositor e painel de contexto.
 * Quem usa passa `key={conversaId}`, então trocar de Conversa começa do zero.
 */
export function AreaDaConversa({
  daEquipe,
  conversaId,
  conversa,
  mensagemInicial,
  painel,
  aoComecar,
  aoAtualizar,
  aoAbrirMenu,
}: Props) {
  const embarques = useRecurso("embarques", listarEmbarques);

  const [rascunho, setRascunho] = useState("");
  const estado = useConversa({ conversaId, mensagemInicial, aoAtualizar, aoRecusarInicial: setRascunho });
  const [erroAoComecar, setErroAoComecar] = useState<string | null>(null);
  const campo = useRef<HTMLTextAreaElement>(null);

  async function enviar(texto: string) {
    if (conversaId) return estado.enviar(texto);
    setErroAoComecar(null);
    try {
      await aoComecar(texto);
    } catch (erro) {
      setErroAoComecar(mensagemDeErro(erro));
      throw erro;
    }
  }

  function perguntarSobre(embarque: Embarque) {
    setRascunho(`Como está o embarque do CT-e ${embarque.chave_cte}?`);
    painel.fecharGaveta();
    campo.current?.focus();
  }

  const status = conversa?.status ?? null;
  const semMensagens =
    estado.mensagens.length === 0 && estado.emConstrucao === null && !estado.aguardando;
  const mostrarBoasVindas = semMensagens && (!conversaId || estado.historicoCarregado);
  const erro = estado.erro ?? erroAoComecar;
  /** Sem histórico não há conversa para mostrar: o aviso oferece buscar de novo. */
  const semHistorico = conversaId !== null && !estado.historicoCarregado;

  return (
    <>
      <main id="conteudo" className="flex min-w-0 flex-1 flex-col">
        <Cabecalho
          titulo={conversa?.titulo || "Nova conversa"}
          status={status}
          conexao={conversaId ? estado.conexao : null}
          painelAberto={painel.aberto || painel.naGaveta}
          aoAbrirMenu={aoAbrirMenu}
          aoAlternarPainel={painel.alternar}
        />

        {mostrarBoasVindas ? (
          <BoasVindas
            aoEscolher={(texto) => void enviar(texto).catch(() => undefined)}
          />
        ) : (
          <ListaDeMensagens
            mensagens={estado.mensagens}
            emConstrucao={estado.emConstrucao}
            aguardando={estado.aguardando}
            acaoAtual={estado.acaoAtual}
            historicoCarregado={estado.historicoCarregado || !conversaId}
            status={status}
            aoAvaliar={estado.avaliar}
          />
        )}

        <div className="shrink-0 px-3 pb-3 sm:px-6 sm:pb-4">
          {erro && (
            <Aviso
              className="mx-auto mb-3 max-w-[760px]"
              acao={
                semHistorico && (
                  <button
                    type="button"
                    onClick={() => void estado.buscarHistorico()}
                    className="shrink-0 font-semibold underline underline-offset-2"
                  >
                    Tentar de novo
                  </button>
                )
              }
              aoDispensar={() => {
                estado.dispensarErro();
                setErroAoComecar(null);
              }}
            >
              {erro}
            </Aviso>
          )}
          <Compositor
            campo={campo}
            valor={rascunho}
            aoMudar={setRascunho}
            aoEnviar={enviar}
            ocupado={estado.ocupada}
          />
        </div>
      </main>

      <PainelDeContexto
        painel={painel}
        embarques={embarques.dados}
        erroDosEmbarques={embarques.erro}
        aoRecarregarEmbarques={() => void embarques.recarregar()}
        aoUsarEmbarque={perguntarSobre}
        comBastidores={daEquipe}
        passos={estado.passos}
        desfecho={estado.desfecho}
        trabalhando={estado.ocupada}
      />
    </>
  );
}
