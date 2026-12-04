"""Step 7: the review app's in-tray: one copy of every test document with the pipeline's answers, confidence, where on the
page each value came from, and the business warnings. Made from the saved predictions of one system.

  python scripts/build_queue.py [--system lora]

Output: results/queue.json (read by app/server.py)
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from intake import checks, config, data, locate, reader, schema, scoring  # noqa: E402

QUALITIES = ["scan", "photo", "digital"]


def build(system):
    preds = scoring.load(system, "test")
    if not preds:
        sys.exit(f"no test predictions for {system}; run scripts/evaluate.py {system} first")
    val = scoring.load(system, "val")
    t = scoring.choose_threshold(val) if val else 1.01
    recs = data.by_id()
    # One copy of each document in the in-tray (the test set has every document as digital, scan and photo):
    # rotate which quality is shown, so the tray has a mix like a real morning's mail.
    sources = sorted({p["source"] for p in preds})
    show = {s: QUALITIES[i % 3] for i, s in enumerate(sources)}
    docs = []
    for p in preds:
        if p["quality"] != show[p["source"]]:
            continue
        r = recs[p["id"]]
        boxes = reader.boxes_for(r)
        fields = []
        for f in schema.fields(p["doc_type"]):
            fv = p["fields"][f]
            fields.append({"field": f, "label": schema.label(p["doc_type"], f), "kind": schema.kind(p["doc_type"], f),
                           "value": fv["value"], "conf": fv["conf"],
                           "unsure": fv["conf"] < t or not scoring.doc_conf_ok(p, t),
                           "box": locate.find(p["doc_type"], f, fv["value"], boxes)})
        values = {x["field"]: x["value"] for x in fields}
        docs.append({"id": p["id"], "doc_type": p["doc_type"], "type_label": schema.DOC_TYPE_LABEL[p["doc_type"]],
                     "quality": p["quality"], "image": reader.display_image(r), "reader": p["reader"],
                     "seconds": round(p["seconds"] + (p.get("read_seconds") or 0), 1), "fields": fields,
                     "warnings": checks.run(p["doc_type"], values),
                     "title": values.get("insured") or values.get("named_insured") or values.get("applicant_name") or p["id"]})
    docs.sort(key=lambda d: (d["id"][:4], d["id"]))
    out = {"system": system, "threshold": t, "as_of": config.AS_OF.isoformat(), "requirements": config.REQUIRE,
           "documents": docs}
    (config.RESULTS / "queue.json").write_text(json.dumps(out, indent=1), encoding="utf-8", newline="\n")
    print(f"queue: {len(docs)} documents, threshold {t}, "
          f"{sum(any(f['unsure'] for f in d['fields']) for d in docs)} need review")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--system", default="lora")
    build(ap.parse_args().system)
