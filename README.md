# Horatio

Suporte de logística com IA: responde dúvidas a partir de documentos, rastreia embarques e cota frete no [Ariel](https://github.com/mclovin137/ariel), e abre um chamado quando precisa de uma pessoa. Roda com modelos locais, sem custo e sem mandar conversas para fora.

Projeto do Caderno de Ciência da Computação. Todos os dados são sintéticos.

## Rodar em modo demonstração

Precisa só de Docker. Os modelos e o Ariel são falsos, e nenhuma chave é necessária.

```bash
MODELOS_FALSOS=true docker compose up -d --build
MODELOS_FALSOS=true docker compose exec api horatio ingest
```


Abra http://localhost:3000 e entre com `cliente@horatio.test` ou `operador@horatio.test`, senha `demonstracao`.

## Rodar de verdade

1. Suba o [Ariel](https://github.com/mclovin137/ariel) e tenha uma conta nele.
2. Instale o [Ollama](https://ollama.com) e baixe os modelos: `ollama pull qwen2.5:7b` e `ollama pull llama3.1:8b`.
3. Copie `.env.example` para `.env` e preencha `CHAVE_DAS_SESSOES` (`uv run --project backend horatio gerar-chave`).
4. Suba tudo e indexe os documentos:

```bash
docker compose up -d --build
docker compose exec api horatio ingest
```

Sem GPU funciona, mas cada resposta leva dezenas de segundos.

## O que já faz

- Responde com a fonte citada, e diz que não sabe quando não encontra.
- Rastreia por CT-e, nota ou embarque, só o que é do próprio cliente.
- Cota frete e avisa que o valor vale 7 dias.
- Recusa número sem fonte, promessa e tentativa de manipulação.
- Abre chamado com resumo; o atendente responde pela Central e o texto chega na conversa.
- Mostra, por resposta, os trechos, as ferramentas, os tokens, o tempo e as versões usadas.

O que falta e o que ainda não foi medido está no [roadmap](docs/ROADMAP.md).

## Documentação

[Arquitetura](docs/ARQUITETURA.md) · [Operação](docs/operacao.md) · [Verificação](docs/verificacao.md) · [Decisões](docs/adr) · [Vocabulário](CONTEXT.md) · [Regras](docs/rules.md)

## Créditos

Parte do código vem do [suporte-ampere](https://github.com/anwarhermuche/suporte-ampere), de Anwar Hermuche, licença MIT.
