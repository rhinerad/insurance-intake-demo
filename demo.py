"""Try it on documents: python demo.py [--system lora|gepa|baseline|reference] [--csv out.csv] file.pdf photo.jpg ...

Reads each document (PDF text layer, or OCR for images; --reader vision uses the local vision model),
works out what kind of document it is, fills in the fields, marks the ones it is unsure about, and runs the
business checks. Nothing leaves the computer.
"""
import argparse
import csv
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from intake import checks, config, llm, program, reader, schema, scoring  # noqa: E402

MODELS = {"baseline": lambda: config.STUDENT, "gepa": lambda: config.STUDENT, "lora": lambda: config.LORA_MODEL,
          "reference": lambda: config.TEACHER}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--system", default="lora", choices=list(MODELS))
    ap.add_argument("--reader", default="auto", choices=["auto", "ocr", "vision"])
    ap.add_argument("--csv", help="append the rows to this CSV file")
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()
    model = MODELS[a.system]()
    instr = program.load_instructions(a.system)
    val = scoring.load(a.system, "val")
    t = scoring.choose_threshold(val) if val else 0.9
    llm.gpu_check()                       # the GPU is shared: take the lock (released when this exits)
    t0 = time.perf_counter()
    llm.chat(model, [{"role": "user", "content": "hi"}], num_predict=1)
    print(f"Model {model} loaded ({time.perf_counter() - t0:.1f} s). Unsure below confidence {t}.")
    rows = []
    for f in a.files:
        p = Path(f)
        if p.suffix.lower() == ".pdf" and a.reader == "auto":
            got = reader.read_pdf(p)
        elif a.reader == "vision":
            got = reader.read_vision(p)
        else:
            got = reader.read_ocr(p)
        out = program.run(model, got["text"], instructions=instr)
        print(f"\n{p.name}: {schema.DOC_TYPE_LABEL[out['doc_type']]}  "
              f"(read {got['seconds']:.1f} s, fields {out['seconds']:.1f} s)")
        values = {}
        for name, fv in out["fields"].items():
            c = program.confidence(fv)
            values[name] = fv["value"]
            mark = "CHECK" if c < t else "ok   "
            print(f"  {mark} {schema.label(out['doc_type'], name):28s} {fv['value']}")
        for w in checks.run(out["doc_type"], values):
            print(f"  WARNING: {w['message']}")
        rows.append({"file": p.name, "doc_type": out["doc_type"], **values})
    if a.csv:
        names = ["file", "doc_type"] + sorted({k for r in rows for k in r} - {"file", "doc_type"})
        new = not Path(a.csv).exists()
        with open(a.csv, "a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=names)
            if new:
                w.writeheader()
            w.writerows(rows)
        print(f"\n{len(rows)} row(s) added to {a.csv}")


if __name__ == "__main__":
    main()
