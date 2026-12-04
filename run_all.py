"""One command for the whole comparison: python run_all.py

Steps that already have output are skipped, so you can stop and re-run, and a clean clone (which has the
sample data and the recorded answers) rebuilds the scoreboard, chart, review in-tray and replay without a GPU.
Pass --fresh to redo everything (needs Ollama, a GPU, and for the fine-tune a Python with Unsloth in TRAIN_PYTHON).
The cloud column runs only with CLOUD_OK=1 and a key; otherwise it is skipped.
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable
TRAIN_PY = os.environ.get("TRAIN_PYTHON") or PY
S = "scripts/"

# (name, command, output that means "done" (None = always run, it is quick), optional)
STEPS = [
    ("make the sample documents", [PY, S + "generate_data.py"], "data/test.jsonl", False),
    ("read: PDF text layer", [PY, S + "read_documents.py", "pdf"], None, False),
    ("read: OCR on scans and photos", [PY, S + "read_documents.py", "ocr"], None, False),
    ("read: vision model on scans and photos", [PY, S + "read_documents.py", "vision"], None, False),
    ("choose the reader (validation only)", [PY, S + "choose_reader.py"], "results/reader_choice.json", False),
    ("tune the prompt (GEPA)", [PY, S + "tune_prompt.py"], "results/gepa_instructions.json", False),
    ("prepare fine-tune data", [PY, S + "prepare_finetune.py"], "data/finetune.jsonl", False),
    ("fine-tune (LoRA)", [TRAIN_PY, S + "train_lora.py"], "results/lora_train.json", False),
    ("score: plain small model", [PY, S + "evaluate.py", "baseline"], None, False),
    ("score: prompt-tuned", [PY, S + "evaluate.py", "gepa"], None, False),
    ("score: fine-tuned", [PY, S + "evaluate.py", "lora"], None, False),
    ("score: larger local model", [PY, S + "evaluate.py", "reference"], None, False),
    ("score: cloud model (only with CLOUD_OK=1)", [PY, S + "evaluate_cloud.py"], None, True),
    ("scoreboard, chart and site card", [PY, S + "scoreboard.py"], None, False),
    ("review app in-tray", [PY, S + "build_queue.py"], None, False),
    ("replay files for the website", [PY, S + "make_replay.py"], None, False),
]

GENERATED = ["data/docs", "data/pages", "data/text", "data/all.jsonl", "data/train.jsonl", "data/val.jsonl",
             "data/test.jsonl", "data/finetune.jsonl", "results"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", action="store_true", help="delete generated data and results, then redo everything")
    a = ap.parse_args()
    if a.fresh:
        for g in GENERATED:
            p = ROOT / g
            shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    for name, cmd, done, optional in STEPS:
        if done and (ROOT / done).exists():
            print(f"== skip: {name} ({done} exists)")
            continue
        print(f"== {name}", flush=True)
        r = subprocess.run(cmd, cwd=ROOT)
        if r.returncode:
            if optional:
                print(f"   (skipped: {name})")
                continue
            sys.exit(f"step failed: {name}")


if __name__ == "__main__":
    main()
