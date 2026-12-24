# acoes

As ferramentas que o agente pode chamar (`tools.py`) e os chamados (`chamado.py`).

| Ação | Quem tem | Altera dados |
|---|---|---|
| `consultar_base_de_conhecimento` | todos | não |
| `rastrear_embarque` | todos, por chave do CT-e, nota fiscal ou número do embarque | não |
| `listar_embarques` | todos | não |
| `cotar_frete` | só o papel `CLIENTE` | grava uma cotação no Ariel, válida por 7 dias |
| `abrir_chamado` | todos | sim, uma vez por assunto |

O cliente nunca é argumento: o Ariel é chamado com a sessão de quem escreveu. Uma falha do Ariel volta ao modelo como texto, para ele explicar em vez de inventar.
