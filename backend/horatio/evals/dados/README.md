# Dados dos evals

> Os rótulos de `rotulos_humanos.csv` ainda são sugestões de um modelo de IA: `revisado` está em `nao` até uma pessoa conferir. Enquanto isso, a calibração mede a concordância com as sugestões, e avisa.

- **`golden_rag.csv`**: 51 perguntas e o documento que responde, com uma resposta de referência. As adversariais parecem falar de outro documento.
- **`golden_agente.csv`**: 66 cenários com intenção, primeira ação, desfecho e se o guardrail deve barrar. `particao` separa `dev` (para ajustar) de `teste` (para o número final). `contem` e `nao_contem` conferem a resposta por código. Mensagens anteriores vêm separadas por `||`.
- **`rotulos_humanos.csv`**: 40 respostas aprovadas ou reprovadas, com a crítica, para calibrar o juiz.
