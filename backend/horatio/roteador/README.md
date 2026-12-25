# roteador

Uma pergunta de escolha (texto em `regras/roteador.yaml`) separa a mensagem em `duvida`, `transacao` ou `quer_humano`, e isso define o caminho no grafo. A última resposta do chatbot vai junto, porque "sim, pode" só faz sentido com ela.

`intencao_obvia` decide em código o que não precisa de modelo: um CT-e, o número de uma nota, "meus embarques", uma cotação com peso, ou um pedido claro por uma pessoa. Nos três primeiros, `pedido_obvio.py` já diz também a primeira Ação. Confiança abaixo de `LIMIAR_ROTEADOR` leva ao agente, que tem todas as ferramentas.
