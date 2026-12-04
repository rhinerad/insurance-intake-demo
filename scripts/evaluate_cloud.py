"""Step 5 (cloud column): the same pipeline on one cloud model, for the local-versus-cloud comparison.

Runs ONLY when CLOUD_OK=1 and an Anthropic API key is set (ANTHROPIC_API_KEY in the environment or .env).
It sends the same prompts as the local systems (the text read from each document, never the image), logs
token counts per document, and stops before spending more than CLOUD_BUDGET_USD (default $10).

The cloud model gives no token probabilities, so its confidence comes from the other two signals only:
is the value in the text, and is it well formed.

Prices: checked on https://platform.claude.com/docs/en/about-claude/pricing on 2026-12-04.
Output: results/predictions-cloud-<split>.jsonl and results/cloud_spend.json
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from intake import compare, config, data, program, reader, schema  # noqa: E402
from scripts_common import load_dotenv  # noqa: E402

# USD per million tokens, prompts under 100K tokens (every prompt here is ~1-2K tokens).
PRICES = {"claude-haiku-5-5": {"input": 0.10, "output": 0.50,
                               "source": "Anthropic pricing page, checked 2026-12-04"}}


def call(client, model, msgs, max_tokens=1500):
    system = "\n\n".join(m["content"] for m in msgs if m["role"] == "system")
    rest = [{"role": m["role"], "content": m["content"]} for m in msgs if m["role"] != "system"]
    t0 = time.perf_counter()
    r = client.messages.create(model=model, max_tokens=max_tokens, system=system, messages=rest,
                               output_config={"effort": "low"})
    secs = time.perf_counter() - t0
    text = "".join(b.text for b in r.content if b.type == "text")
    return text, secs, {"input_tokens": r.usage.input_tokens, "output_tokens": r.usage.output_tokens}


def main():
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--splits", default="val,test")
    a = ap.parse_args()
    model = config.CLOUD_MODEL
    if os.environ.get("CLOUD_OK") != "1" or not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Cloud column skipped: set CLOUD_OK=1 and ANTHROPIC_API_KEY (see .env.example) to run it.")
    if model not in PRICES:
        sys.exit(f"No checked price for {model}; add it to PRICES from the vendor's pricing page first.")
    import anthropic

    client = anthropic.Anthropic()
    price = PRICES[model]
    spend_path = config.RESULTS / "cloud_spend.json"
    spend = json.loads(spend_path.read_text()) if spend_path.exists() else {"input_tokens": 0, "output_tokens": 0,
                                                                            "usd": 0.0, "documents": 0}
    for split in a.splits.split(","):
        out_path = config.RESULTS / f"predictions-cloud-{split}.jsonl"
        done = {json.loads(x)["id"] for x in open(out_path, encoding="utf-8")} if out_path.exists() else set()
        with open(out_path, "a", encoding="utf-8", newline="\n") as fout:
            for r in data.load(split):
                if r["id"] in done:
                    continue
                if spend["usd"] >= config.CLOUD_BUDGET_USD:
                    sys.exit(f"Stopped: cloud spend ${spend['usd']:.2f} reached the ${config.CLOUD_BUDGET_USD} budget.")
                text = reader.text_for(r)
                usage, secs = {"input_tokens": 0, "output_tokens": 0}, 0.0
                csig = program.classify_signature()
                out, s, u = call(client, model, program.messages_for(csig, text), 300)
                secs += s
                for k in usage:
                    usage[k] += u[k]
                try:
                    got = program.adapter().parse(csig, out)["doc_type"]
                except Exception:
                    got = out
                dtype = next((t for t in schema.DOC_TYPES if t in (got or "").lower()), "certificate")
                fields = {}
                if dtype == r["doc_type"]:
                    sig = program.extract_signature(dtype)
                    out, s, u = call(client, model, program.messages_for(sig, text))
                    secs += s
                    for k in usage:
                        usage[k] += u[k]
                    try:
                        parsed = program.adapter().parse(sig, out)
                    except Exception:
                        parsed = {n: out[a_:b_].strip() for n, (a_, b_) in
                                  program._field_spans(out, schema.fields(dtype)).items()}
                    for f in schema.fields(dtype):
                        v = str(parsed.get(f) or "").strip()
                        fields[f] = {"value": v, "token_conf": None,
                                     "grounded": program.grounded(dtype, f, v, text),
                                     "well_formed": compare.well_formed(dtype, f, v)}
                else:
                    fields = {f: {"value": "", "token_conf": 0.0, "grounded": True, "well_formed": True}
                              for f in r["gold"]}
                for f, fv in fields.items():
                    fv["conf"] = program.confidence(fv)
                    fv["correct"] = compare.correct(r["doc_type"], f, r["gold"][f], fv["value"])
                cost = (usage["input_tokens"] * price["input"] + usage["output_tokens"] * price["output"]) / 1e6
                spend = {"input_tokens": spend["input_tokens"] + usage["input_tokens"],
                         "output_tokens": spend["output_tokens"] + usage["output_tokens"],
                         "usd": round(spend["usd"] + cost, 6), "documents": spend["documents"] + 1,
                         "model": model, "price": price}
                rec = {"id": r["id"], "source": r["source"], "doc_type": r["doc_type"], "predicted_type": dtype,
                       "quality": r["quality"], "layout": r["layout"], "unseen": r["unseen_layout"],
                       "reader": reader.chosen_reader(r), "class_conf": None, "parsed": True,
                       "seconds": round(secs, 3), "read_seconds": (reader.load(r, reader.chosen_reader(r)) or {}).get("seconds"),
                       "fields": fields, "usage": usage}
                fout.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fout.flush()
                spend_path.write_text(json.dumps(spend, indent=2), encoding="utf-8", newline="\n")
                print(f"{r['id']:15s} {sum(x['correct'] for x in fields.values())}/{len(fields)}  "
                      f"${spend['usd']:.4f} so far", flush=True)


if __name__ == "__main__":
    main()
