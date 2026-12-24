import type { Metadata } from "next";
import { Revisao } from "@/components/atendente/Revisao";

export const metadata: Metadata = { title: "Revisão das respostas" };

export default function PaginaDaRevisao() {
  return <Revisao />;
}
