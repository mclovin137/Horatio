# roteador

Uma pergunta de escolha (texto em `regras/roteador.yaml`) separa a mensagem em `duvida`, `transacao` ou `quer_humano`, e isso define o caminho no grafo. A última resposta do chatbot vai junto, porque "sim, pode" só faz sentido com ela.

`intencao_obvia` decide em código o que não precisa de modelo: uma chave de CT-e ou um pedido claro por uma pessoa. Confiança abaixo de `LIMIAR_ROTEADOR` leva ao agente, que tem todas as ferramentas.
