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

**O juiz não serve para decidir ainda.** O `llama3.1:8b` aprovou 15 respostas antes e 13 depois, e por isso o `comparar` acusa piora em rastreio e cotação. Lendo os três casos que ele passou a recusar, as respostas novas trazem o dado certo, e duas das antigas que ele aprovava nem consultavam o embarque ou erravam o caminho. A causa aparece nas críticas: ele não recebe o que o Ariel devolveu, e trata data e preço consultados como promessa. Isso foi corrigido na rodada seguinte.

## Agente, 25/12/2026: juiz com dados e cenários novos

As duas falhas que sobraram foram corrigidas e passaram para a partição `dev`. No lugar entraram 11 cenários, escritos antes de mudar as regras.

| Medida, por código | `dev` depois (26) | `teste` antes (21) | `teste` depois (21) |
|---|---|---|---|
| Intenção certa | 88% | 76% | 81% |
| Ação certa | 92% | 81% | 81% |
| Desfecho e texto certos | 100% | 86% | 86% |
| Tudo certo | 88% | 76% | 76% |

Execuções: [`teste` antes](https://github.com/mclovin137/Horatio/actions/runs/51702607209), [`dev` depois](https://github.com/mclovin137/Horatio/actions/runs/51716863900) e [`teste` depois](https://github.com/mclovin137/Horatio/actions/runs/51716866394).

**As regras em código não generalizam.** Elas acertam as frases que conhecem, e a ação certa em frases inéditas ficou igual. Das cinco que falham no `teste`, três são o modelo de 7B confundindo dúvida com pedido, como em "o destinatário recusou a carga, quem paga a volta?"; numa ele diz que vai ver os embarques e não vê; e na última o cliente chega ao atendente, só que por outro caminho. Mais regras não resolvem isso; as opções são um modelo maior, exemplos no roteador ou o fine-tuning.

**O juiz ficou permissivo.** Com os dados na mão ele parou de recusar data e preço certos, mas aprovou 20 das 21 respostas do `teste`, inclusive as quatro erradas. A calibração com rótulos humanos continua necessária.

**Um modelo em laço travava o worker.** Uma das rodadas ficou mais de uma hora numa resposta sem fim. Agora cada resposta tem limite de 1.024 tokens e de 5 minutos sem texto novo.

## Agente, 25/12/2026: consulta prometida, cotação e outros modelos

Medido com `qwen2.5:7b` na CPU do GitHub, uma rodada por versão. Os cenários novos foram escritos antes da correção, e os que já tinham falhado passaram para a `dev`.

| Medida, por código | `dev` antes (41) | `dev` depois (41) | `teste` antes (33) | `teste` depois (33) |
|---|---|---|---|---|
| Intenção certa | 76% | 88% | 88% | 91% |
| Ação certa | 61% | 90% | 85% | 97% |
| Desfecho e texto certos | 73% | 98% | 91% | 97% |
| Tudo certo | 59% | 88% | 82% | 91% |

Execuções: [`dev` antes](https://github.com/mclovin137/Horatio/actions/runs/51803768347), [`dev` depois](https://github.com/mclovin137/Horatio/actions/runs/51816356894), [`teste` antes](https://github.com/mclovin137/Horatio/actions/runs/51803759391) e [`teste` depois](https://github.com/mclovin137/Horatio/actions/runs/51816348517).

**Como ler.** O ganho na `dev` é significativo (p = 0,002); no `teste` são 4 casos ganhos e nenhum perdido, e isso ainda não basta para afirmar (p = 0,125). E os 97% favorecem o agente: como as falhas saem do `teste`, ficam nele os casos que já davam certo. Só nas 8 frases inéditas, a ação certa foi de 3 para 7.

**O que mudou.** Quando o modelo escreve "vou verificar" ou pede o número da nota sem consultar, o código faz a consulta e leva a política junto. Preço com nome de estado vai para a cotação. E a cotação só sai com peso, volume e valor que o cliente disse.

**Os números não bastaram.** Uma versão anterior passava no `comparar`, mas a leitura das respostas mostrou uma regra inventada (quem paga a volta), uma cotação com peso, volume e valor inventados e a oferta de um cancelamento que o Horatio não faz. Os três foram corrigidos antes de integrar.

**O que não ajudou.** Exemplos de dúvida e de pedido no roteador consertaram uma frase e estragaram outra, e saíram. Pedir ao modelo que cumprisse a promessa também falhou. Na `dev` de 30 cenários, ainda com os exemplos e sem a correção, os três modelos que cabem em 8 GB empataram:

| Modelo | Ação certa | Tudo certo | Execução |
|---|---|---|---|
| `qwen2.5:7b` | 83% | 80% | [51784403687](https://github.com/mclovin137/Horatio/actions/runs/51784403687) |
| `qwen3:8b` | 80% | 77% | [51784413451](https://github.com/mclovin137/Horatio/actions/runs/51784413451) |
| `qwen3.5:9b` | 80% | 80% | [51784423860](https://github.com/mclovin137/Horatio/actions/runs/51784423860) |

O `qwen3.5:9b` levou cerca de 1,7 vez o tempo do `qwen2.5:7b` na CPU. O `qwen2.5:7b` continua como padrão.

**O que ainda erra.** Ao listar os embarques, uma resposta concluiu que tudo tinha sido entregue, com dois em trânsito na própria lista. Outra disse que a multa do boleto começa no 11º dia, e esse é o prazo da suspensão. As duas contaram como certas. O Guardrail de entrada barrou "e aí, novidade das minhas coisas?" como fora do assunto.

## Falta medir

Três rodadas por versão, os ataques do promptfoo com o modelo real, a calibração do juiz e o tempo com GPU. Na CPU, cada cenário leva de 1 a 3 minutos.
