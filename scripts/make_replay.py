"""Step 8: recorded real outputs for the website's click-through (no model needed to replay them).

Six test documents, two per quality level (digital, scan, photo): for each level one that went straight
through, and one where the model got a field wrong and the review step caught it (flagged as unsure). If a
level has no caught error, the next most useful document is used and that is noted in the file.

Output: results/replay/index.json plus one page image per document in results/replay/
"""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from intake import checks, config, data, locate, reader, schema, scoring  # noqa: E402

SYSTEM = sys.argv[1] if len(sys.argv) > 1 else "lora"


def main():
    preds = scoring.load(SYSTEM, "test")
    if not preds:
        sys.exit(f"no test predictions for {SYSTEM}")
    val = scoring.load(SYSTEM, "val")
    t = scoring.choose_threshold(val) if val else 1.01
    recs = data.by_id()
    out_dir = config.RESULTS / "replay"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    def kind(p):
        unsure = [f for f, fv in p["fields"].items() if fv["conf"] < t]
        wrong = [f for f, fv in p["fields"].items() if not fv["correct"]]
        caught = [f for f in wrong if f in unsure]
        escaped = [f for f in wrong if f not in unsure]
        return unsure, wrong, caught, escaped

    chosen = []
    for q in ("digital", "scan", "photo"):
        pool = [p for p in preds if p["quality"] == q and p["predicted_type"] == p["doc_type"]]
        clean = [p for p in pool if not kind(p)[0] and not kind(p)[1]]
        caught = [p for p in pool if kind(p)[2] and not kind(p)[3]]
        types_used = {c["doc_type"] for c, _ in chosen}
        pick = lambda xs: sorted(xs, key=lambda p: (p["doc_type"] in types_used, p["id"]))[0] if xs else None  # noqa: E731
        a = pick(clean)
        b = pick([p for p in caught if not a or p["source"] != a["source"]])
        if a:
            chosen.append((a, "went straight through: nothing flagged, every field right"))
        if b:
            chosen.append((b, "the model got a field wrong; it was flagged as unsure and a person fixed it"))
        if not a or not b:
            spare = [p for p in pool if p not in [c for c, _ in chosen]]
            spare.sort(key=lambda p: (len(kind(p)[3]), -len(kind(p)[2]), p["id"]))
            for p in spare[: 2 - bool(a) - bool(b)]:
                chosen.append((p, "closest available example at this quality level (see escaped_errors)"))

    index = {"system": SYSTEM, "threshold": t, "as_of": config.AS_OF.isoformat(), "sample_data": True,
             "note": "Real outputs recorded from the pipeline on held-out SAMPLE documents.", "documents": []}
    for p, why in chosen:
        r = recs[p["id"]]
        img = config.DATA / reader.display_image(r)
        dest = f"{p['id']}{img.suffix}"
        shutil.copy(img, out_dir / dest)
        boxes = reader.boxes_for(r)
        unsure, wrong, caught, escaped = kind(p)
        fields = []
        for f in schema.fields(p["doc_type"]):
            fv = p["fields"][f]
            fields.append({"field": f, "label": schema.label(p["doc_type"], f), "model_value": fv["value"],
                           "confidence": fv["conf"], "unsure": fv["conf"] < t, "model_was_right": fv["correct"],
                           "after_review": r["gold"][f] if fv["conf"] < t else fv["value"],
                           "box": locate.find(p["doc_type"], f, fv["value"], boxes)})
        final = {x["field"]: x["after_review"] for x in fields}
        index["documents"].append({
            "id": p["id"], "doc_type": p["doc_type"], "type_label": schema.DOC_TYPE_LABEL[p["doc_type"]],
            "quality": p["quality"], "image": dest, "why_chosen": why, "seconds": round(p["seconds"] + (p.get("read_seconds") or 0), 2),
            "reader": p["reader"], "fields": fields, "caught_by_review": caught, "escaped_errors": escaped,
            "warnings": checks.run(p["doc_type"], final)})
        print(f"{p['id']:16s} {why}")
    (out_dir / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
