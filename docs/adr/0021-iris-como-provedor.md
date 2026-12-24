# Íris como provedor de modelos

O Horatio pode pedir a resposta à [Íris](https://github.com/mclovin137/Iris), o gateway de IA dos projetos, com `PROVEDOR_*=iris`. Ela fala o formato da OpenAI, então basta outro endereço no `ChatOpenAI`. Em `MODELO_*` vai o **perfil**: `suporte` no gerador e `decisao` no trabalhador, que precisa de erro, e não de texto pronto, quando nenhum modelo responde.

Assim o Horatio não guarda chave de provedor, e trocar de modelo não exige publicar de novo. O padrão continua sendo o Ollama ([ADR 0018](0018-modelos-locais-por-padrao.md)); a Íris é escolha explícita.

Limites:

- `max_retries=0`: a Íris já troca de modelo dentro de um prazo só.
- Sem modelo, o perfil `suporte` devolve um texto fixo que promete um atendente. O Horatio ainda não lê o cabeçalho `X-Iris-Degradado` para abrir o chamado sozinho.
- Em perfil mascarado, o modelo externo vê `[cnpj]` no lugar do número. Uma Ação que receba esse valor como argumento não encontra nada.
- O juiz dos evals deve continuar em um modelo fixo, porque a Íris pode trocar de modelo no meio.
- Com a Íris fora do ar, vale o tratamento de erro que já existe para qualquer provedor.
