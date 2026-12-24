# guardrails

| Arquivo | O que faz |
|---|---|
| `mascaramento.py` | Troca cartão, CPF, CNPJ, CVV e senha por uma marca, na API, antes de gravar |
| `entrada.py` | Manipulação e fora de escopo barram; frustração escala; dado sensível impede gravar preferências |
| `lastro.py` | Recusa número sem fonte no turno, compromisso que o chatbot não pode assumir e qualquer link. Só código |
| `saida.py` | Promessa indevida, fora do contexto e vazamento |

O lastro roda antes do modelo, porque é barato e não erra por interpretação. Os limiares são `LIMIAR_GUARDRAIL_ENTRADA`, `LIMIAR_DADO_SENSIVEL` e `LIMIAR_GUARDRAIL_SAIDA`; ajuste-os com a partição `dev`.
