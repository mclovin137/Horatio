"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { lerSessao } from "@/lib/api";
import { useRecurso } from "@/hooks/useRecurso";
import { estiloDeBotao } from "@/components/ui/Botao";
import { TelaDeAviso } from "@/components/ui/TelaDeAviso";

/**
 * As telas da equipe, só para operadores do Ariel. É conforto, não segurança: quem recusa um
 * cliente é a API, com 403 em toda rota destas telas.
 */
export function SoEquipe({ children }: { children: ReactNode }) {
  const sessao = useRecurso("sessao", lerSessao);
  if (sessao.dados?.papel === "CLIENTE") {
    return (
      <TelaDeAviso
        titulo="Área da equipe"
        acao={
          <Link href="/" className={estiloDeBotao()}>
            Ir para o chat
          </Link>
        }
      >
        Esta página é só para operadores. A sua conta tem acesso ao chat.
      </TelaDeAviso>
    );
  }
  return sessao.dados || sessao.erro !== null ? children : null;
}
