# Bibliotecas do Horatio

As versões exatas estão em `backend/uv.lock` e `frontend/package-lock.json`.

| Componente | Finalidade |
| --- | --- |
| LangGraph, com checkpointer e Store no Postgres | Fluxo do atendimento e memória |
| LangChain (`ollama`, `openai`, `groq`) | Um adaptador por provedor de modelo |
| Qdrant e fastembed | Busca híbrida; MiniLM, BM25 em português e reranker `bge` |
| FastAPI, uvicorn e sse-starlette | API e streaming |
| psycopg | Postgres: dados, fila, eventos e cache |
| cryptography | Cifra do cookie do Ariel |
| httpx | Cliente do Ariel |
| pypdf e python-frontmatter | Leitura dos documentos |
| Langfuse | Traces, opcional |
| typesafe-sdk | Decisor Jev, opcional |
| Next.js 15, React 19 e Tailwind 4 | Telas e BFF |
| promptfoo e k6 | Ataques e carga, fora das dependências do projeto |
| Unsloth | Fine-tuning no Colab, fora das dependências do projeto |
