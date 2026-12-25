# Avaliações

Só entram números medidos, com a origem.

## Busca, 24/12/2026

51 perguntas sobre 28 documentos, com os modelos de verdade na CPU do GitHub ([execução](https://github.com/mclovin137/Horatio/actions/runs/51665275252)). Todas as variantes usam MiniLM e o chunker de Markdown. A meta de Recall@5 é 0,85.

| Reranker | Recall@5 | MRR | Tempo por busca |
|---|---|---|---|
| `bge`, o padrão | 1,00 | 0,96 | 2,0 s |
| `colbert` | 0,96 | 0,80 | 0,02 s |
| nenhum | 0,94 | 0,79 | 0,01 s |

**Como ler.** A base é pequena, e as perguntas foram escritas por quem escreveu os documentos. Isso favorece o resultado; perguntas de clientes reais devem acertar menos. Os 2 segundos do `bge` consomem sozinhos a meta de 2 segundos até o primeiro texto.

## Agente, 24 e 25/12/2026

`qwen2.5:7b` no Ollama, na CPU do GitHub, uma rodada por versão. Os ajustes olharam só a partição `dev`; a `teste` ficou para o número final.

| Medida, por código | `dev` antes (24) | `dev` depois (24) | `teste` depois (12) |
|---|---|---|---|
| Intenção certa | 83% | 92% | 83% |
| Ação certa | 71% | 96% | 83% |
| Desfecho e texto certos | 79% | 100% | 92% |
| Tudo certo | 58% | 92% | 75% |

Execuções: [antes](https://github.com/mclovin137/Horatio/actions/runs/51671565114), [depois, `dev`](https://github.com/mclovin137/Horatio/actions/runs/51696738883) e [depois, `teste`](https://github.com/mclovin137/Horatio/actions/runs/51696741010). O ganho em ação certa é significativo (6 casos ganhos, nenhum perdido, p = 0,03); os outros não têm casos suficientes para afirmar.

**O que mudou.** Rastreio e lista saem do código quando a mensagem já traz o embarque. O filtro sugerido pelo modelo na busca foi desligado: ele escondia o documento com o prazo de avaria. Horário e tipo de dia passaram a exigir fonte, depois de o modelo inventar que a coleta fecha às 17h (o certo é 14h).

**A meta de 95% de ação certa não foi atingida na partição `teste`.** As falhas de lá: "tem alguma carga minha atrasada?" não lista os embarques, e "quero cotar um frete para Minas" vai para o caminho de dúvida.

**O juiz não serve para decidir ainda.** O `llama3.1:8b` aprovou 15 respostas antes e 13 depois, e por isso o `comparar` acusa piora em rastreio e cotação. Lendo os três casos que ele passou a recusar, as respostas novas trazem o dado certo, e duas das antigas que ele aprovava nem consultavam o embarque ou erravam o caminho. A causa aparece nas críticas: ele não recebe o que o Ariel devolveu, e trata data e preço consultados como promessa. Falta passar esses dados a ele e calibrá-lo com os 40 rótulos, que esperam conferência humana.

## Falta medir

Três rodadas por versão, os ataques do promptfoo com o modelo real, a calibração do juiz e o tempo com GPU. Na CPU, cada cenário leva de 1 a 3 minutos.
