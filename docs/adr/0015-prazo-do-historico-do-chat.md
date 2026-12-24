# Prazo para o histórico do chat, apagado pelo worker

Uma conversa pode ter dado comercial e pessoal, e guardá-la para sempre só aumenta o estrago de um vazamento. A conversa parada há mais de `HISTORICO_DIAS` (180) é apagada por inteiro, numa transação: mensagens, sinais e revisões, jobs da fila (que guardam o texto), identificação, propostas não confirmadas, o checkpoint do LangGraph e o registro do atendimento na memória do cliente. As instruções da equipe e as preferências do cliente também ficam, porque não pertencem a uma conversa.

A conversa que abriu chamado não é apagada por padrão: ela pode ser a prova de um atendimento. `HISTORICO_COM_CHAMADO_DIAS` define um prazo para ela, e então o chamado sai junto. `horatio historico situacao` mostra quantas estão nessa situação. Também esperam a conversa com mensagem na fila e a que aguarda a decisão de um encaixe.

Quem apaga é o worker, ao começar e de hora em hora, em lotes de 100 e só com a fila vazia. Uma tarefa agendada fora do sistema foi rejeitada por ser mais uma peça que alguém pode esquecer de ligar. Marcar como apagada, em vez de apagar, foi rejeitado porque o texto continuaria no banco.

Limites: os backups do Postgres e, com `LANGFUSE_CONTEUDO=true`, os traces do Langfuse guardam cópias e têm prazos próprios, que este código não alcança. Os 180 dias são um ponto de partida, não uma orientação jurídica: uma operação real precisa definir o prazo com um advogado.
