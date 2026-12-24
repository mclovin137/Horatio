# frontend

As telas do Horatio, em Next.js 15 com Tailwind 4.

| Tela | Quem | O que tem |
|---|---|---|
| `/entrar` | todos | Login com a conta do Ariel |
| `/` | todos | Chat e os últimos embarques; operadores veem também os bastidores |
| `/atendente` | operador | Chamados, resposta ao cliente e instruções por cliente |
| `/atendente/revisao` | operador | Números do chatbot e respostas para julgar |
| `/avaliacao` | operador | Execuções dos evals e amostra ao vivo |

Nenhuma regra de domínio mora aqui. O contrato está em `lib/api.ts` e `lib/sse.ts`, os rótulos em `lib/rotulos.ts`, as cores em `app/globals.css` e a marca em `lib/marca.ts`.

## O BFF

O navegador só fala com este servidor. `app/api/` troca o cookie da sessão (`HttpOnly`, `SameSite=Strict`, prefixo `__Host-` em produção) pelo token que a API espera. Só passam os caminhos e cabeçalhos de uma lista, o corpo tem limite, e tudo que não é leitura exige o mesmo `Origin`.

| Variável | Para quê |
|---|---|
| `API_INTERNA` | Endereço da API. Obrigatória em produção |
| `BFF_SEGREDO` | O mesmo valor da API |
| `CABECALHO_DO_IP` | Onde o proxy informa o IP. Padrão: o último item do `X-Forwarded-For` |
| `ORIGEM_PUBLICA` | A origem do site. Com ela, os cabeçalhos `X-Forwarded-*` não contam |

Para desenvolver: `npm ci && npm run dev`, com a API em `http://localhost:8000`.
