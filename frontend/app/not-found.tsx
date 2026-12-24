import Link from "next/link";
import { estiloDeBotao } from "@/components/ui/Botao";
import { TelaDeAviso } from "@/components/ui/TelaDeAviso";

export default function NaoEncontrada() {
  return (
    <TelaDeAviso
      titulo="Esta página não existe"
      acao={
        <Link href="/" className={estiloDeBotao()}>
          Ir para o chat
        </Link>
      }
    >
      O endereço pode ter mudado ou ter sido digitado com um erro.
    </TelaDeAviso>
  );
}
