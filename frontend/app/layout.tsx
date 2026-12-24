import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import { MARCA } from "@/lib/marca";
import "./globals.css";

// As fontes vêm do npm (fontsource), e não do Google: o build não depende da rede.
const sans = localFont({
  src: "../node_modules/@fontsource-variable/overpass/files/overpass-latin-wght-normal.woff2",
  weight: "100 900",
  variable: "--fonte-sans",
  display: "swap",
});
const mono = localFont({
  src: [
    { path: "../node_modules/@fontsource/ibm-plex-mono/files/ibm-plex-mono-latin-400-normal.woff2", weight: "400" },
    { path: "../node_modules/@fontsource/ibm-plex-mono/files/ibm-plex-mono-latin-500-normal.woff2", weight: "500" },
  ],
  variable: "--fonte-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: { default: MARCA.nome, template: `%s · ${MARCA.nome}` },
  description: MARCA.descricao,
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#eff3f6" },
    { media: "(prefers-color-scheme: dark)", color: "#0d161d" },
  ],
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="pt-BR" className={`${sans.variable} ${mono.variable}`}>
      {/* extensões do navegador costumam injetar atributos no body */}
      <body suppressHydrationWarning>
        <a
          href="#conteudo"
          className="sr-only z-50 rounded-lg bg-marca px-4 py-2.5 text-sm font-medium text-marca-texto focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
        >
          Ir para o conteúdo
        </a>
        {children}
      </body>
    </html>
  );
}
