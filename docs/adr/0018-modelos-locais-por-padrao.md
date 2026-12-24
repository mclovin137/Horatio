# Modelos locais por padrão

Os papéis de gerador e trabalhador usam `qwen2.5:7b`, e o juiz, `llama3.1:8b`, todos no Ollama. Assim nenhuma conversa sai da máquina e o custo é zero. O juiz é de outra família para não aprovar o próprio estilo.

`DECISOR=llm` faz os guardrails e o roteador com o trabalhador. O Jev continua disponível com `DECISOR=jev`, mas manda o texto a um serviço externo. OpenAI e Groq seguem a mesma lógica: só por escolha explícita.

Limites: a probabilidade que um LLM escreve não é calibrada, então os limiares precisam ser ajustados na partição `dev`. Sem GPU, um modelo de 7B não chega à meta de 2 segundos.
