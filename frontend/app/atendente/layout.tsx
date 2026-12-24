import type { Metadata } from "next";
import { SoEquipe } from "@/components/acesso/SoEquipe";

export const metadata: Metadata = { title: "Central do Atendente" };

export default function LayoutDoAtendente({ children }: Readonly<{ children: React.ReactNode }>) {
  return <SoEquipe>{children}</SoEquipe>;
}
