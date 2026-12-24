# memoria

O que atravessa conversas, no Store do LangGraph, separado por usuário (o namespace leva o hash do e-mail).

| Parte | O que guarda | Quem escreve |
|---|---|---|
| Episódica | Ações, desfecho e data de cada conversa, sem texto livre | o código, no fim do turno |
| Procedural: instruções | Como atender o cliente | o atendente, na Central |
| Procedural: preferências | A forma de falar que o cliente pediu, até 5 itens de 120 caracteres | o trabalhador |

As preferências são texto do cliente dentro do prompt de sistema, uma porta para injeção que dura entre conversas. Por isso são normalizadas na escrita e na leitura, valem só para a forma, e o atendente vê e apaga cada uma.
