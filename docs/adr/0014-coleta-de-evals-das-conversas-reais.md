# Coleta de evals das conversas reais, com revisão de uma pessoa

Os conjuntos de eval foram escritos antes de haver uso, e ninguém sabe se eles se parecem com o que os clientes perguntam. Cada resposta do chat passa a deixar uma linha em `sinais_do_turno`: intenção, reprovações, bloqueio, documentos, cache, tempo e a nota do cliente. Nenhum texto da conversa entra ali. O executor do grafo junta os sinais e o worker grava depois da mensagem; se a gravação falhar, a resposta sai do mesmo jeito. Os sinais não seguem para o navegador, porque contam qual guardrail barrou.

Vão para a fila de revisão as respostas com nota ruim, reprovadas pelo guardrail de saída ou escritas sem nenhum trecho. Uma pessoa lê a conversa, julga, corrige o texto e confirma que ele não identifica ninguém. A tela já sugere o texto sem o nome de quem se identificou, e-mail e telefone, mas isso é só uma ajuda: nenhuma expressão regular reconhece um dado pessoal escrito por extenso. O texto revisado é apagado depois de `REVISAO_DIAS`, e o descarte não guarda texto nenhum. A exportação grava CSVs numa pasta à parte, que o git ignora, e juntar aos goldens é uma decisão manual.

Mandar toda conversa direto para um conjunto de eval foi rejeitado pela exposição de dados de clientes e porque um caso sem julgamento não ensina nada. Usar só o Langfuse foi rejeitado porque ele é opcional e, por padrão, não recebe o texto. A resposta de emergência não pede nota: a hora é errada para perguntar.

Limites: a resposta reprovada na primeira tentativa e corrigida em seguida não fica guardada. A reprovada duas vezes, que o cliente não recebeu, fica numa tabela à parte (`respostas_reprovadas`) até alguém revisar ou o prazo da revisão acabar. O prazo do histórico do chat está no ADR 0015.
