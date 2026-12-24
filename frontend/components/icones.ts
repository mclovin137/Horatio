import {
  BookOpenText,
  Brain,
  Calculator,
  Headset,
  LifeBuoy,
  MapPin,
  PenLine,
  Route,
  Save,
  Search,
  ShieldCheck,
  Truck,
  Workflow,
  type LucideIcon,
} from "lucide-react";
import type { NoDoGrafo, NomeDaAcao } from "@/lib/api";

export const ICONE_DA_ACAO: Record<NomeDaAcao, LucideIcon> = {
  consultar_base_de_conhecimento: BookOpenText,
  rastrear_embarque: MapPin,
  listar_embarques: Truck,
  cotar_frete: Calculator,
  abrir_chamado: LifeBuoy,
};

export const ICONE_DO_NO: Record<NoDoGrafo, LucideIcon> = {
  carregar_memoria: Brain,
  guardrail_entrada: ShieldCheck,
  roteador: Route,
  recuperar_contexto: Search,
  gerar_resposta: PenLine,
  agente: Workflow,
  guardrail_saida: ShieldCheck,
  escalar: Headset,
  salvar_memoria: Save,
};

export const iconeDaAcao = (nome: string): LucideIcon =>
  ICONE_DA_ACAO[nome as NomeDaAcao] ?? Workflow;

export const iconeDoNo = (no: string): LucideIcon => ICONE_DO_NO[no as NoDoGrafo] ?? Workflow;
