"""Treina um adaptador LoRA com as respostas aprovadas e exporta para o Ollama. Roda no Colab, com GPU.

Uso: python treinar.py treino.jsonl validacao.jsonl
Saída: horatio_gguf/, com o modelo em q4_k_m, e perdas.json."""

import json
import sys

# O Unsloth precisa ser importado antes do trl e do transformers.
from unsloth import FastLanguageModel
from unsloth.chat_templates import get_chat_template, train_on_responses_only

from datasets import load_dataset
from trl import SFTConfig, SFTTrainer

BASE = "unsloth/Qwen2.5-7B-Instruct-bnb-4bit"
CONTEXTO = 2048
SEMENTE = 42


def main(treino: str, validacao: str) -> None:
    modelo, tokenizer = FastLanguageModel.from_pretrained(BASE, max_seq_length=CONTEXTO, load_in_4bit=True)
    tokenizer = get_chat_template(tokenizer, chat_template="qwen-2.5")
    # Rank baixo: o que se ensina é a forma da resposta. Os fatos vêm da busca e do Ariel.
    modelo = FastLanguageModel.get_peft_model(
        modelo,
        r=8,
        lora_alpha=16,
        lora_dropout=0,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
        use_gradient_checkpointing="unsloth",
        random_state=SEMENTE,
    )

    dados = load_dataset("json", data_files={"treino": treino, "validacao": validacao})
    dados = dados.map(lambda c: {"text": tokenizer.apply_chat_template(c["messages"], tokenize=False)})
    treinador = SFTTrainer(
        model=modelo,
        tokenizer=tokenizer,
        train_dataset=dados["treino"],
        eval_dataset=dados["validacao"],
        args=SFTConfig(
            dataset_text_field="text",
            per_device_train_batch_size=2,
            gradient_accumulation_steps=4,
            num_train_epochs=2,
            learning_rate=1e-4,
            warmup_steps=5,
            optim="adamw_8bit",
            weight_decay=0.01,
            eval_strategy="epoch",
            logging_steps=5,
            seed=SEMENTE,
            output_dir="treino",
            report_to="none",
        ),
    )
    # A perda conta só o que o assistente escreve, não a pergunta.
    treinador = train_on_responses_only(
        treinador,
        instruction_part="<|im_start|>user\n",
        response_part="<|im_start|>assistant\n",
    )
    treinador.train()
    with open("perdas.json", "w", encoding="utf-8") as arquivo:
        json.dump(treinador.state.log_history, arquivo, indent=2)
    modelo.save_pretrained_gguf("horatio", tokenizer, quantization_method="q4_k_m")


if __name__ == "__main__":
    main(*sys.argv[1:3])
