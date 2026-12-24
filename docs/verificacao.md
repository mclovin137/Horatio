# Comandos de verificação

Pré-requisitos: Python 3.12 com `uv`, Node 22, PostgreSQL 16 com pgvector e Qdrant 1.19. `docker compose up -d postgres qdrant` sobe os dois últimos.

| Comando | O que comprova | Limite |
| --- | --- | --- |
| `cd backend && uv run pytest -q` | Regras, grafo, fila, API, busca e permissões, com PostgreSQL e Qdrant reais | Modelos falsos; sem banco, os testes de integração são pulados |
| `cd backend && uv run ruff check . && uv run ruff format --check .` | Estilo | — |
| `cd frontend && npx tsc --noEmit && npm run lint && npm run build` | Tipos, estilo e compilação das telas | Não abre o navegador |
| `uv run --project backend horatio-evals rag --so-retrieval` | Recall@5 e MRR com embeddings e reranker reais | Não mede a resposta |
| `uv run --project backend horatio-evals agente` | Intenção, ação e desfecho com o modelo real | Precisa do Ollama com os modelos do `.env` |
| `uv run --project backend horatio-evals comparar --antes a.json --depois b.json` | Se a versão nova piorou, com McNemar e bootstrap | Precisa de rodadas das duas versões |
| `scripts/teste/integracao-ariel.sh` | Login, rastreio, cotação e isolamento contra o Ariel de verdade | Precisa do jar do Ariel, PostgreSQL e RabbitMQ |
| `npx promptfoo eval -c seguranca/promptfooconfig.yaml` | Ataques contra o sistema no ar | Os textos são fixos; não gera ataques novos |
| `k6 run carga/conversa.js` | Tempo até a resposta com usuários simultâneos | Depende da máquina e do modelo |

A CI rápida roda em PR para `dev`; a completa, em PR para `main`. `avaliacao-busca` roda quando a busca muda. `avaliacao-agente` é manual, roda o modelo na CPU do GitHub e leva horas.
