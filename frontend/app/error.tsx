"use client";

import { useEffect } from "react";
import { Botao } from "@/components/ui/Botao";
import { TelaDeAviso } from "@/components/ui/TelaDeAviso";

/** Uma falha ao desenhar qualquer tela. A mensagem técnica fica no console. */
export default function Falha({ error, reset }: { error: Error; reset: () => void }) {
  useEffect(() => console.error(error), [error]);
  return (
    <TelaDeAviso titulo="Esta tela parou de funcionar" acao={<Botao onClick={reset}>Tentar de novo</Botao>}>
      Suas conversas estão salvas. Se continuar, recarregue a página.
    </TelaDeAviso>
  );
}
