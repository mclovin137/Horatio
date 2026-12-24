# rag

A base de conhecimento indexada no Qdrant, com busca híbrida.

1. **Ingestão.** `horatio ingest` lê Markdown (metadados no frontmatter) e PDF (metadados num `.yaml` ao lado). Só o que mudou é indexado de novo; o que saiu da pasta é apagado.
2. **Filtro obrigatório.** Público (`cliente` ou `interno`) e vigência, aplicados pelo código em toda consulta.
3. **Filtro sugerido, desligado por padrão** (`SELF_QUERYING`). Categoria e tipo, lidos da pergunta pelo trabalhador. Se vierem poucos trechos, perde um campo por vez. Com o modelo local e poucos documentos, ele escondia o documento certo.
4. **Busca.** Vetor denso e BM25 em português, fundidos com RRF numa chamada só.
5. **Reranker.** `bge` por padrão, na CPU do worker.

Chunker, embedder e reranker são trocáveis por configuração, e cada par de embedder e chunker tem uma coleção própria. `cache.py` guarda os trechos de uma pergunta repetida por 24 horas ([ADR 0013](../../../docs/adr/0013-cache-da-busca-no-postgres.md)); depois de mudar o código da busca, rode `horatio cache limpar`.
