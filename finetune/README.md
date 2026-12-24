# Fine-tuning

Ajusta a forma das respostas (tom, tamanho e citação da fonte) com LoRA. Fatos não entram aqui: vêm da busca e do Ariel.

> Escrito e ainda não executado: precisa de GPU e de respostas aprovadas por uma pessoa.

1. **Juntar os dados.** Aprove ou corrija respostas em `/atendente/revisao`. Com 100 ou mais, rode `uv run --project backend horatio-evals dataset-lora`. Ele grava `treino.jsonl` e `validacao.jsonl` em `coletados/lora`, sem perguntas repetidas e com os dados pessoais escondidos.
2. **Treinar.** Abra um notebook com GPU no Colab, envie os dois arquivos e `treinar.py`, e rode `!pip install unsloth` e `!python treinar.py treino.jsonl validacao.jsonl`. Se a perda de validação em `perdas.json` subir na segunda época, use só uma.
3. **Levar para o Ollama.** Baixe o `.gguf`, ajuste o `FROM` do `Modelfile` e rode `ollama create horatio -f Modelfile`.
4. **Comparar.** Rode os evals com `MODELO_GERADOR=qwen2.5:7b` e com `MODELO_GERADOR=horatio`, três vezes cada, e passe pelo `horatio-evals comparar`. Se o ajustado não ganhar, ou piorar rastreio ou ataques, fica o original.

Os dados de treino e o modelo não vão para o Git: `coletados/` e `*.gguf` estão no `.gitignore`.
