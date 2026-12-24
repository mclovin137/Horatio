# Operação

## Configuração

Tudo vem do `.env`; os valores e o motivo de cada um estão em `.env.example`. Os que não podem faltar fora do modo demonstração:

| Variável | O que acontece sem ela |
|---|---|
| `CHAVE_DAS_SESSOES` | O sistema não sobe. Mínimo de 32 caracteres |
| `ARIEL_URL` | O login falha. Fora da sua máquina ou da rede interna, use HTTPS: a senha passa por aqui |
| `BFF_SEGREDO` | Num servidor, qualquer um na rede interna chamaria a API |

Trocar `CHAVE_DAS_SESSOES` derruba o acesso ao Ariel de quem está logado; basta entrar de novo.

O Ariel aceita 10 logins por minuto por endereço, e para ele todos chegam do endereço do Horatio. O Horatio limita cada IP a 5 por minuto, mas duas pessoas ainda enchem a cota juntas. Com muitos usuários, aumente o limite do Ariel para o endereço do Horatio.

## Rotinas

| Quando | Comando |
|---|---|
| Documento novo ou mudado | `horatio ingest` |
| Mudou o código da busca | `horatio cache limpar` |
| Ver o que o prazo vai apagar | `horatio historico situacao` |

O worker apaga sozinho as conversas paradas há mais de `HISTORICO_DIAS`.

## Langfuse local

O trace de cada turno é opcional e vai para o Langfuse na própria máquina. Use o compose oficial, em outra pasta:

```bash
git clone --depth 1 https://github.com/langfuse/langfuse
cd langfuse && docker compose up -d
```

Troque os segredos marcados com `CHANGEME`, crie um projeto em http://localhost:3000 (mude a porta de um dos dois) e ponha as chaves no `.env`:

```bash
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_BASE_URL=http://host.docker.internal:3001
```

Por padrão vão só tempos, tokens e decisões. `LANGFUSE_CONTEUDO=true` manda também o texto; use só com o Langfuse local.

## Carga

`k6 run -e EMAIL=... -e SENHA=... carga/conversa.js` simula conversas e falha se a resposta passar do limite. O tempo até o primeiro texto aparece em `/atendente/revisao`.

## Num servidor

O compose da raiz é para desenvolvimento: a senha do banco é fixa e o Qdrant não tem chave. Num servidor, troque as duas, ponha HTTPS na frente do frontend e não exponha a API, o Postgres nem o Qdrant. O proxy precisa acrescentar o IP do navegador ao `X-Forwarded-For`, ou informá-lo em outro cabeçalho (`CABECALHO_DO_IP`): é por ele que o limite de tentativas funciona.
