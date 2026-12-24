# grafo

O fluxo de um turno em nove nós: `carregar_memoria`, `guardrail_entrada`, `roteador`, `recuperar_contexto`, `gerar_resposta`, `agente`, `guardrail_saida`, `escalar` e `salvar_memoria`. O desenho está em [ARQUITETURA](../../../docs/ARQUITETURA.md).

- `nos.py` tem os nós, `construtor.py` liga, `estado.py` diz o que dura a conversa e o que zera por turno.
- `executor.py` roda o grafo para um job e traduz em eventos. O caminho interno (`etapa`) só vai para operadores.
- `resposta_do_chamado.py` leva a resposta do atendente à conversa e ao estado do grafo.

O agente faz no máximo 4 passos por turno, e 2 falhas seguidas de ferramenta abrem um chamado. É a única pasta que importa das outras; um teste garante.
