# Base do Vitarumo, com Qdrant e Next.js

O projeto parte do Vitarumo, que deriva do [suporte-ampere](https://github.com/anwarhermuche/suporte-ampere) (MIT, crédito mantido em `LICENSE`). A fila, o streaming, os guardrails, a revisão e as avaliações já estavam prontos e testados; o domínio clínico saiu inteiro, e entrou o de logística.

O caderno prevê pgvector e Angular. Ficam Qdrant e Next.js, que a base já usa: trocar os dois custaria semanas e não mudaria nenhum requisito. O pgvector também exigiria refazer a busca híbrida com BM25 em português.

Consequência: um serviço a mais para operar (Qdrant). `Retriever` é uma interface, e a troca fica possível sem tocar no grafo.
