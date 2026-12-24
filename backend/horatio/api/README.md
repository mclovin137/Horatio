# api

Contrato em FastAPI, sem lógica de domínio. O navegador não fala com ela: o frontend faz o papel de BFF e manda o token da sessão em `Authorization`, o IP em `X-Ip-Do-Cliente` e o segredo em `X-Bff-Segredo`.

| Rotas | Quem |
|---|---|
| `POST /acesso/entrar`, `POST /acesso/sair`, `GET /health` | sem sessão |
| `GET /acesso/eu`, `/conversas`, `/embarques` e o stream | qualquer sessão, só o que é dela |
| `/atendente/*`, `/avaliacao/*` | papel `OPERADOR` |

- **Login.** Repassa ao Ariel. No máximo 4 por vez por processo; 429 por excesso de tentativas; falha do Ariel responde 503 e não conta contra a pessoa.
- **Mensagem.** Mascarada antes de gravar. Responde 202, e repetir o `message_id` não duplica.
- **Stream.** Escuta o canal antes de responder e reenvia a última resposta ao reconectar.
- **Dono da conversa.** Vem da sessão. Conversa de outra pessoa responde 404.

Com `BFF_SEGREDO`, toda chamada sem o segredo recebe 403, menos `/health`. `/docs` e `/openapi.json` não são servidos.
