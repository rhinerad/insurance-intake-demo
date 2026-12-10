"""Step 4a: turn the train and validation documents into fine-tuning examples (never the test set).

Each example is the exact chat the pipeline sends the model (classification and extraction), followed by the
right answer. The text is what the chosen reader got from the document, OCR mistakes included, so the model
learns to cope with scans. The answers are known exactly because a script wrote the documents.
Output: data/finetune.jsonl
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from intake import config, data, program, reader, schema  # noqa: E402


def main():
    ad = program.adapter()
    n = 0
    with open(config.DATA / "finetune.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for split in ("train", "val"):
            for r in data.load(split):
                text = reader.text_for(r)
                pairs = [(program.classify_signature(), {"doc_type": r["doc_type"]}),
                         (program.extract_signature(r["doc_type"]), {k: r["gold"][k] for k in schema.fields(r["doc_type"])})]
                for sig, answer in pairs:
                    msgs = program.messages_for(sig, text)
                    content = ad.format_assistant_message_content(sig, answer)
                    f.write(json.dumps({"id": r["id"], "messages": msgs + [{"role": "assistant", "content": content}]},
                                       ensure_ascii=False) + "\n")
                    n += 1
    print(f"wrote {n} examples to data/finetune.jsonl")


if __name__ == "__main__":
    main()
