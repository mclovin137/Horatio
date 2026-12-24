import type { Metadata } from "next";
import { SoEquipe } from "@/components/acesso/SoEquipe";

export const metadata: Metadata = { title: "Avaliação" };

export default function LayoutDaAvaliacao({ children }: Readonly<{ children: React.ReactNode }>) {
  return <SoEquipe>{children}</SoEquipe>;
}
