# Roadmap

Segue as semanas do projeto Horatio no Caderno de Ciência da Computação. "Medido" exige número registrado; "escrito" quer dizer que o código existe e ainda não rodou com o recurso real.

| Etapa | Pronto quando | Situação |
|---|---|---|
| 1. Base e observabilidade | O sistema responde sem chave nenhuma, e cada turno vira um trace | concluída; o trace no Langfuse local ainda não foi conferido |
| 2. Conjunto dourado e harness | 51 perguntas de busca e 66 cenários do agente, com `dev` e `teste` separados | concluída; os 40 rótulos do juiz são sugestões e esperam revisão humana |
| 3. Busca | Recall@5 de 0,85 ou mais | concluída: [1,00](avaliacoes.md), numa base pequena |
| 4. Ferramentas do Ariel | Rastreio, lista e cotação no escopo do cliente | concluída, conferida contra o Ariel de verdade |
| 5. Telas | Chat, central de chamados, revisão e avaliação | concluída |
| 6. Guardrails e ataques | Nenhum vazamento nos ataques | regras em código testadas; [agente medido](avaliacoes.md) com o modelo real; faltam os ataques do promptfoo |
| 7. Fine-tuning | A versão ajustada ganha na comparação ou é descartada | escrito; depende de GPU e de 100 respostas aprovadas |
| 8. Carga e portão na CI | Primeiro texto em menos de 2 s com GPU | portão da busca ligado; carga escrita, falta GPU |

## O que depende do dono

1. Conferir os 40 rótulos em `backend/horatio/evals/dados/rotulos_humanos.csv` e trocar `revisado` para `sim`.
2. Rodar as avaliações com o modelo num computador com GPU.
3. Aprovar respostas na tela de revisão até juntar 100, e treinar no Colab ([finetune](../finetune/README.md)).
4. No GitHub: exigir `gate-rapida` em `dev` e `gate` em `main`.
5. Autorizar a promoção para `main` e o deploy.
