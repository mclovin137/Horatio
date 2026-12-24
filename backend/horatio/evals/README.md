# Evals

Nenhum roda no pytest, porque todos usam modelo de verdade.

| Eval | O que mede |
|---|---|
| `rag` | Recall@5 e MRR por variante; fidelidade e relevância, pelo juiz |
| `agente` | Intenção, ação e desfecho por código; resolução, pelo juiz |
| `calibracao` | O juiz contra os rótulos humanos, com correção de Rogan-Gladen |

```bash
uv run --project backend horatio-evals rag --so-retrieval
uv run --project backend horatio-evals agente --particao dev --saida antes.json
uv run --project backend horatio-evals comparar --antes antes.json --depois depois.json
uv run --project backend horatio-evals relatorio
```

Rode três vezes cada versão e repita `--antes` e `--depois`: o modelo não responde igual duas vezes. A regra de decisão está no [ADR 0019](../../../docs/adr/0019-comparacao-de-avaliacoes.md).

As rodadas completas ficam em `execucoes_de_eval` e aparecem em `/avaliacao`, que também dispara uma amostra de 3 casos ao vivo.

## Casos das conversas reais

Respostas com nota ruim, reprovadas ou sem trecho entram em `/atendente/revisao`. Depois de julgadas, `horatio-evals exportar --pasta coletados` grava os CSVs no formato dos goldens, e `horatio-evals dataset-lora` grava as aprovadas para o fine-tuning. A pasta `coletados/` fica fora do Git, e juntar aos goldens é manual.
