"""Step 4b: LoRA fine-tune of the small model with Unsloth, then load it into Ollama.

Run with a Python environment that has Unsloth (see requirements-train.txt). Needs an NVIDIA GPU; a 1.5B
model trains in a few minutes on a 16 GB card.

  python scripts/train_lora.py                # train, export to GGUF, `ollama create insurance-intake-lora`

Output: finetune/lora/ (adapter), finetune/gguf/ (the merged model), results/lora_train.json
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from intake import config, llm  # noqa: E402

OLLAMA_TEMPLATE_FROM = os.environ.get("OLLAMA_TEMPLATE_FROM", config.STUDENT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=float, default=3)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--lr", type=float, default=2e-4)
    a = ap.parse_args()
    llm.gpu_check()

    from unsloth import FastLanguageModel  # import first: it patches transformers
    from unsloth.chat_templates import train_on_responses_only
    from datasets import Dataset
    from trl import SFTConfig, SFTTrainer

    rows = [json.loads(line) for line in open(config.DATA / "finetune.jsonl", encoding="utf-8")]
    model, tok = FastLanguageModel.from_pretrained(config.STUDENT_HF, max_seq_length=4096, load_in_4bit=False,
                                                   dtype=None)
    model = FastLanguageModel.get_peft_model(model, r=a.rank, lora_alpha=a.rank, lora_dropout=0, bias="none",
                                             target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                                                             "gate_proj", "up_proj", "down_proj"],
                                             random_state=config.SEED)
    texts = Dataset.from_list([{"text": tok.apply_chat_template(r["messages"], tokenize=False)} for r in rows])
    out = ROOT / "finetune"
    trainer = SFTTrainer(model=model, processing_class=tok, train_dataset=texts,
                         args=SFTConfig(dataset_text_field="text", per_device_train_batch_size=4,
                                        gradient_accumulation_steps=2, num_train_epochs=a.epochs,
                                        learning_rate=a.lr, warmup_ratio=0.05, lr_scheduler_type="cosine",
                                        logging_steps=5, save_strategy="no", optim="adamw_8bit",
                                        seed=config.SEED, report_to="none", output_dir=str(out / "trainer")))
    # Learn the answers only, not the prompt.
    trainer = train_on_responses_only(trainer, instruction_part="<|im_start|>user\n",
                                      response_part="<|im_start|>assistant\n")
    stats = trainer.train()
    model.save_pretrained(str(out / "lora"))
    tok.save_pretrained(str(out / "lora"))

    model.save_pretrained_gguf(str(out / "gguf"), tok, quantization_method="q4_k_m")
    gguf = sorted((out / "gguf").glob("*Q4_K_M*.gguf")) or sorted(out.glob("gguf*/*Q4_K_M*.gguf"))
    if not gguf:
        sys.exit("export left no Q4_K_M GGUF file")
    # Same chat template and settings as the plain model in Ollama, only the weights differ.
    base = subprocess.run(["ollama", "show", OLLAMA_TEMPLATE_FROM, "--modelfile"], capture_output=True,
                          text=True, check=True).stdout.replace("\r", "")
    lines = [f"FROM {gguf[0].resolve().as_posix()}" if ln.startswith("FROM ") else ln for ln in base.splitlines()]
    (out / "Modelfile").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    subprocess.run(["ollama", "create", config.LORA_MODEL, "-f", str(out / "Modelfile")], check=True)

    report = {"base": config.STUDENT_HF, "examples": len(rows), "epochs": a.epochs, "rank": a.rank, "lr": a.lr,
              "train_loss": stats.training_loss, "runtime_s": stats.metrics.get("train_runtime"),
              "ollama_model": config.LORA_MODEL}
    del model, trainer                     # free the GPU before the lock is released
    import gc

    import torch
    gc.collect()
    torch.cuda.empty_cache()
    config.RESULTS.mkdir(exist_ok=True)
    (config.RESULTS / "lora_train.json").write_text(json.dumps(report, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
