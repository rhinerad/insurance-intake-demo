"""Step 2: read the text off every document.

  python scripts/read_documents.py pdf      text layer of the digital PDFs
  python scripts/read_documents.py ocr      RapidOCR on every scan and photo (CPU), plus digital pages for boxes
  python scripts/read_documents.py vision   the local vision model on every scan and photo (GPU)

Documents already read are skipped. Output: data/text/<id>.<reader>.json
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from intake import config, data, llm, reader  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reader", choices=["pdf", "ocr", "vision"])
    ap.add_argument("--splits", default="train,val,test")
    a = ap.parse_args()
    splits = a.splits.split(",")
    rows = [r for r in data.load() if r["split"] in splits]
    rows = [r for r in rows if (r["quality"] == "digital") == (a.reader == "pdf")]
    config.TEXT.mkdir(parents=True, exist_ok=True)
    todo = [r for r in rows if not reader.path_for(r, a.reader).exists()]
    print(f"{a.reader}: {len(rows) - len(todo)} done, {len(todo)} to read", flush=True)
    if todo and a.reader == "vision":
        llm.gpu_check()
    for i, r in enumerate(todo, 1):
        path = config.DATA / r["file"]
        out = {"pdf": reader.read_pdf, "ocr": reader.read_ocr, "vision": reader.read_vision}[a.reader](path)
        reader.path_for(r, a.reader).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8", newline="\n")
        print(f"{i:3d}/{len(todo)} {r['id']:16s} {len(out['text']):5d} chars  {out['seconds']:5.1f}s", flush=True)


if __name__ == "__main__":
    main()
