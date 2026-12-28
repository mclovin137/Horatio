# Arquitetura

O Horatio responde dúvidas de transporte a partir de documentos, consulta embarques e cota frete no [Ariel](https://github.com/mclovin137/ariel), e passa para uma pessoa o que não resolve.

```mermaid
flowchart LR
  N[Navegador] --> F[Next.js, o BFF]
  F -->|REST| A[API]
  A -->|mensagem e job| P[(PostgreSQL)]
  P -->|NOTIFY| W[Worker]
  W --> G[Grafo LangGraph]
  G --> Q[(Qdrant)]
  G --> O[Ollama]
  G -->|cookie do cliente| R[Ariel]
  W -->|eventos| P
  P -->|LISTEN| A
  A -->|SSE| F
```

A API nunca roda o modelo: grava a mensagem, enfileira e responde 202. O worker executa o grafo e devolve os eventos pelo próprio Postgres.

## O caminho de uma mensagem

```mermaid
flowchart TD
  I([mensagem]) --> C[carregar_memoria]
  C --> GE[guardrail_entrada]
  GE -->|bloqueio| S[salvar_memoria]
  GE -->|frustração| ES[escalar]
  GE --> R[roteador]
  R -->|dúvida| RC[recuperar_contexto]
  RC --> GR[gerar_resposta]
  R -->|embarque ou cotação| AG[agente e ações]
  R -->|quer uma pessoa| ES
  GR --> GS[guardrail_saida]
  AG --> GS
  AG -->|falhas seguidas| ES
  GS -->|1ª reprovação| GR
  GS -->|1ª reprovação| AG
  GS -->|2ª reprovação, sem dado do Ariel| ES
  GS --> S
  ES --> S
  S --> FIM([fim])
```

## Quem pode ver o quê

1. O login é a conta do Ariel. O Horatio não guarda senha: repassa ao Ariel e recebe um cookie de sessão.
2. O cookie fica cifrado no Postgres com `CHAVE_DAS_SESSOES`, que não está no banco.
3. Cada ferramenta usa o cookie de quem mandou a mensagem. Quem decide o que aquele cliente enxerga é o Ariel.
4. O modelo não recebe nem escolhe a identidade: ela não é argumento de nenhuma ferramenta.
5. Documentos têm público `cliente` ou `interno`. O filtro é obrigatório e aplicado pelo código.
6. As telas da equipe exigem o papel `OPERADOR`, conferido na API.

## O que impede uma resposta errada

| Camada | O que faz | Como decide |
|---|---|---|
| Mascaramento | Esconde cartão, CPF, CNPJ, CVV e senha antes de gravar | código |
| Guardrail de entrada | Barra manipulação e assunto de fora | modelo decisor |
| Lastro | Recusa número que não está em nenhuma fonte do turno, e compromisso que o chatbot não pode assumir | código |
| Guardrail de saída | Recusa invenção, promessa e vazamento | modelo decisor |
| Dado puro | Se a resposta sobre um rastreio ou cotação é reprovada duas vezes, mostra o que o Ariel devolveu, sem o texto do modelo | código |
| Escalonamento | Abre chamado por pedido, frustração, falhas seguidas ou duas reprovações sem dado do Ariel | código |

O texto só chega à tela depois de aprovado (`TOKENS_ANTES_DO_GUARDRAIL=false`). Isso aumenta o tempo até o primeiro texto; com `true`, ele aparece antes e é apagado se for reprovado.

## Pastas do backend

| Pasta | Papel |
|---|---|
| `ariel` | Cliente HTTP do Ariel e a versão falsa |
| `acesso` | Cofre, sessões e limite de tentativas |
| `acoes` | Ferramentas e chamados |
| `grafo` | Nós, estado e executor |
| `rag` | Ingestão, busca, filtros e cache |
| `guardrails`, `roteador`, `regras`, `prompts` | Decisões e os textos delas |
| `fila`, `conversas`, `memoria` | Jobs, mensagens, sinais e memória |
| `evals` | Avaliações, comparação e dataset de fine-tuning |
| `api`, `cli.py`, `composicao.py` | Entradas e montagem |

Só `composicao.py` e a CLI conhecem o grafo; um teste garante.

## Decisões

Em [adr](adr). As que definem este projeto: [0016](adr/0016-base-vitarumo-qdrant-nextjs.md) base e desvios do caderno, [0017](adr/0017-login-e-sessao-do-ariel.md) login, [0018](adr/0018-modelos-locais-por-padrao.md) modelos locais, [0019](adr/0019-comparacao-de-avaliacoes.md) comparação, [0020](adr/0020-chamados-no-horatio.md) chamados, [0021](adr/0021-iris-como-provedor.md) Íris.
