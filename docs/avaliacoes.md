# Avaliações

Só entram números medidos, com a origem.

## Busca, 24/12/2026

51 perguntas sobre 28 documentos, com os modelos de verdade na CPU do GitHub ([execução](https://github.com/mclovin137/Horatio/actions/runs/51665275252)). Todas as variantes usam MiniLM e o chunker de Markdown. A meta de Recall@5 é 0,85.

| Reranker | Recall@5 | MRR | Tempo por busca |
|---|---|---|---|
| `bge`, o padrão | 1,00 | 0,96 | 2,0 s |
| `colbert` | 0,96 | 0,80 | 0,02 s |
| nenhum | 0,94 | 0,79 | 0,01 s |

**Como ler.** A base é pequena, e as perguntas foram escritas por quem escreveu os documentos. Isso favorece o resultado; perguntas de clientes reais devem acertar menos. O filtro sugerido não foi medido, porque depende de um LLM. Os 2 segundos do `bge` consomem sozinhos a meta de 2 segundos até o primeiro texto.

## Falta medir

Agente, guardrails, juiz e ataques com o modelo real, e o tempo com GPU.
