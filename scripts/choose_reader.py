"""Step 2b: pick the reader for scans and for photos, by measured results on VALIDATION documents only.

Two numbers per reader and quality level:
  values_readable  share of the right field values that appear, as written, in the text read
                   (if a value is not in the text, no model can copy it out)
  text_similarity  how close the text is to the digital PDF's text layer for the same document (0-1)
The reader with the higher values_readable wins; test documents are measured too, for the report only.
Output: results/reader_choice.json
"""
import difflib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from intake import compare, config, data, reader, schema  # noqa: E402


def norm(s):
    return " ".join((s or "").lower().split())


def value_present(doc_type, field, gold, text, gold_text_layer):
    """Is the value, as printed on the page, in the text?"""
    if gold in ("", None):
        return None
    k = schema.kind(doc_type, field)
    if k in ("yesno", "set", "enum", "int"):
        return None                                   # judgments, not copied text: not a reader question
    if k in ("money", "date"):
        from intake.program import grounded
        return grounded(doc_type, field, gold, text)
    return norm(gold) in norm(text)


def main():
    rows = [r for r in data.load() if r["quality"] != "digital"]
    digital = {r["source"]: reader.text_for(r, "pdf") for r in data.load() if r["quality"] == "digital"}
    stats = {}
    for r in rows:
        for name in ("ocr", "vision"):
            res = reader.load(r, name)
            if not res:
                continue
            key = (r["split"], r["quality"], name)
            s = stats.setdefault(key, {"present": 0, "values": 0, "sim": [], "secs": []})
            for f in schema.fields(r["doc_type"]):
                p = value_present(r["doc_type"], f, r["gold"][f], res["text"], digital[r["source"]])
                if p is not None:
                    s["values"] += 1
                    s["present"] += bool(p)
            s["sim"].append(difflib.SequenceMatcher(None, norm(res["text"]), norm(digital[r["source"]])).ratio())
            s["secs"].append(res["seconds"])
    table = {}
    for (split, q, name), s in sorted(stats.items()):
        table.setdefault(split, {}).setdefault(q, {})[name] = {
            "documents": len(s["sim"]), "values_readable": round(100 * s["present"] / max(s["values"], 1), 1),
            "text_similarity": round(sum(s["sim"]) / len(s["sim"]), 3),
            "median_seconds": round(sorted(s["secs"])[len(s["secs"]) // 2], 2)}
    chosen = {}
    for q in ("scan", "photo"):
        cands = table.get("val", {}).get(q, {})
        full = [n for n in cands if cands[n]["documents"] == sum(1 for r in rows if r["split"] == "val"
                                                                  and r["quality"] == q)]
        chosen[q] = max(full, key=lambda n: cands[n]["values_readable"]) if full else "ocr"
    out = {"chosen": chosen, "rule": "higher values_readable on validation documents", "measured": table}
    config.RESULTS.mkdir(exist_ok=True)
    (config.RESULTS / "reader_choice.json").write_text(json.dumps(out, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
