"""Step 5: run one system over the validation and test documents and save every answer with its confidence.

Systems:
  baseline   small local model, plain instructions
  gepa       small local model, instructions tuned by GEPA
  lora       small local model, fine-tuned (LoRA)
  reference  larger local model, plain instructions
  cloud      one cloud model (scripts/evaluate_cloud.py; needs a key and CLOUD_OK=1)

Validation answers are used only to set the review threshold; the test answers are what the scoreboard reports.
Output: results/predictions-<system>-<split>.jsonl
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from intake import compare, config, data, llm, program, reader  # noqa: E402

SYSTEMS = {
    "baseline": lambda: (config.STUDENT, None),
    "gepa": lambda: (config.STUDENT, program.load_instructions("gepa")),
    "lora": lambda: (config.LORA_MODEL, None),
    "reference": lambda: (config.TEACHER, None),
}


def score_record(r, out, reader_name):
    g = r["gold"]
    fields = {}
    for f, fv in out["fields"].items():
        fields[f] = {**fv, "conf": program.confidence(fv),
                     "correct": compare.correct(r["doc_type"], f, g[f], fv["value"])}
    return {"id": r["id"], "source": r["source"], "doc_type": r["doc_type"], "predicted_type": out["doc_type"],
            "quality": r["quality"], "layout": r["layout"], "unseen": r["unseen_layout"], "reader": reader_name,
            "class_conf": out["class_conf"], "parsed": out["parsed"], "seconds": out["seconds"],
            "read_seconds": (reader.load(r, reader_name) or {}).get("seconds"), "fields": fields,
            "usage": out.get("usage"), "raw": out.get("raw")}       # raw answer kept so it can be re-parsed


def run(system, split):
    model, instructions = SYSTEMS[system]()
    rows = data.load(split)
    config.RESULTS.mkdir(exist_ok=True)
    out_path = config.RESULTS / f"predictions-{system}-{split}.jsonl"
    done = set()
    if out_path.exists():
        done = {json.loads(x)["id"] for x in open(out_path, encoding="utf-8")}
    if all(r["id"] in done for r in rows):
        print(f"{system} {split}: all {len(rows)} documents already scored")
        return out_path
    llm.gpu_check()
    llm.chat(model, [{"role": "user", "content": "hi"}], num_predict=1)     # load the model before timing
    with open(out_path, "a", encoding="utf-8", newline="\n") as fout:
        for i, r in enumerate(rows, 1):
            if r["id"] in done:
                continue
            rname = reader.chosen_reader(r)
            text = reader.text_for(r, rname)
            try:
                out = program.run(model, text, instructions=instructions)
                if out["doc_type"] != r["doc_type"]:
                    # Wrong type: the fields of the right type are all missing. Count them as wrong, not skipped.
                    out = {**out, "fields": {f: {"value": "", "token_conf": 0.0, "grounded": True,
                                                 "well_formed": True} for f in r["gold"]}}
            except Exception as e:                                      # a broken answer counts against it
                print(f"   error on {r['id']}: {type(e).__name__}: {e}", flush=True)
                out = {"doc_type": "?", "class_conf": None, "parsed": False, "seconds": 0.0,
                       "fields": {f: {"value": "", "token_conf": 0.0, "grounded": True, "well_formed": True}
                                  for f in r["gold"]}}
            rec = score_record(r, out, rname)
            fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fout.flush()
            right = sum(x["correct"] for x in rec["fields"].values())
            print(f"{i:3d}/{len(rows)} {system:9s} {r['id']:15s} {right:2d}/{len(rec['fields'])} "
                  f"{out['seconds']:5.1f}s", flush=True)
    return out_path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("system", choices=SYSTEMS)
    ap.add_argument("--splits", default="val,test")
    a = ap.parse_args()
    for s in a.splits.split(","):
        print("saved", run(a.system, s))
