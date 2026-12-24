# regras

As perguntas dos guardrails e do roteador, em YAML, para serem lidas e revisadas sem programar: `guardrail_entrada.yaml`, `guardrail_saida.yaml` e `roteador.yaml`. Cada regra diz quando é sim, quando é não e o que acontece quando dispara. Um arquivo inválido falha ao iniciar, não no meio de uma conversa.

Ao mudar um texto, aumente `versao`: ela aparece em cada resposta na tela de revisão. Ver [ADR 0007](../../../docs/adr/0007-regras-do-jev-em-yaml.md).
