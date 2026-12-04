"""Step 5 (cloud column): the same pipeline on one cloud model, Claude Haiku 5.5, for local-versus-cloud.

Run through Claude Code in print mode (`claude -p`, no tools, no MCP servers, our own system prompt) on the
owner's subscription, not through a separate API key. It sends exactly the prompts the local systems get (the
text read from each document, never the image), test documents only, and logs the token counts Claude Code
reports for every call. Cost per 1,000 documents is computed from those token counts at the vendor's API list
price: every input token (including Claude Code's own scaffolding and cache writes) at the base input price,
so it slightly overstates what a direct API call would cost.

The cloud model gives no token probabilities, and it is run on test documents only, so its review rule is
fixed in advance rather than tuned: a field goes to a person if its value is not in the text or is malformed.

Prices: checked on https://platform.claude.com/docs/en/about-claude/pricing on 2026-12-04.
Output: results/predictions-cloud-test.jsonl and results/cloud_spend.json
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from intake import compare, config, data, program, reader, schema  # noqa: E402

# USD per million tokens, prompts under 100K tokens (every prompt here is ~1-2K tokens).
PRICES = {"claude-haiku-5-5": {"input": 0.10, "output": 0.50,
                               "source": "Anthropic pricing page, checked 2026-12-04"}}


SCRATCH = Path(tempfile.gettempdir()) / "intake-cloud-cwd"     # run outside the repo: no project settings


def call(model, msgs, max_tokens=None):
    """One call through Claude Code. Returns (text, seconds, usage)."""
    system = "\n\n".join(m["content"] for m in msgs if m["role"] == "system")
    user = "\n\n".join(m["content"] for m in msgs if m["role"] != "system")
    SCRATCH.mkdir(exist_ok=True)
    # The system prompt goes in a file: on Windows `claude` is a .cmd wrapper that cuts arguments at a line break.
    with tempfile.NamedTemporaryFile("w", suffix=".txt", dir=SCRATCH, delete=False, encoding="utf-8") as fh:
        fh.write(system)
    cmd = [shutil.which("claude") or "claude", "-p", "--model", model, "--tools", "", "--strict-mcp-config",
           "--system-prompt-file", fh.name, "--output-format", "json", "--no-session-persistence"]
    t0 = time.perf_counter()
    for attempt in range(3):
        r = subprocess.run(cmd, input=user, capture_output=True, text=True, encoding="utf-8", cwd=SCRATCH,
                           timeout=300)
        try:
            out = json.loads(r.stdout)
            if not out.get("is_error"):
                break
        except ValueError:
            out = {"is_error": True}
        time.sleep(5 * (attempt + 1))
    secs = time.perf_counter() - t0
    Path(fh.name).unlink(missing_ok=True)
    if out.get("is_error"):
        print(f"   cloud call failed: {(r.stderr or r.stdout)[:200]!r}", flush=True)
    u = out.get("usage") or {}
    usage = {"input_tokens": u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
             + u.get("cache_read_input_tokens", 0), "output_tokens": u.get("output_tokens", 0),
             "claude_code_cost_usd": out.get("total_cost_usd", 0.0)}
    return out.get("result", "") if not out.get("is_error") else "", secs, usage


def run_one(model, r):
    text = reader.text_for(r)
    usage = {"input_tokens": 0, "output_tokens": 0, "claude_code_cost_usd": 0.0}
    secs = 0.0

    def add(u):
        for k in usage:
            usage[k] += u[k]

    csig = program.classify_signature()
    out, s, u = call(model, program.messages_for(csig, text))
    secs += s
    add(u)
    try:
        got = program.adapter().parse(csig, out)["doc_type"]
    except Exception:
        got = out
    dtype = next((t for t in schema.DOC_TYPES if t in (got or "").lower()), "certificate")
    fields = {f: {"value": "", "token_conf": 0.0, "grounded": True, "well_formed": True} for f in r["gold"]}
    parsed_ok = True
    if dtype == r["doc_type"]:
        sig = program.extract_signature(dtype)
        out, s, u = call(model, program.messages_for(sig, text))
        secs += s
        add(u)
        try:
            parsed = program.adapter().parse(sig, out)
        except Exception:
            parsed_ok = False
            parsed = {n: out[a:b].strip() for n, (a, b) in program._field_spans(out, schema.fields(dtype)).items()}
        for f in schema.fields(dtype):
            v = str(parsed.get(f) or "").strip()
            fields[f] = {"value": v, "token_conf": None if out else 0.0,     # a failed call is never "confident"
                         "grounded": program.grounded(dtype, f, v, text),
                         "well_formed": compare.well_formed(dtype, f, v)}
    for f, fv in fields.items():
        fv["conf"] = program.confidence(fv)
        fv["correct"] = compare.correct(r["doc_type"], f, r["gold"][f], fv["value"])
    return {"id": r["id"], "source": r["source"], "doc_type": r["doc_type"], "predicted_type": dtype,
            "quality": r["quality"], "layout": r["layout"], "unseen": r["unseen_layout"],
            "reader": reader.chosen_reader(r), "class_conf": None, "parsed": parsed_ok, "seconds": round(secs, 3),
            "read_seconds": (reader.load(r, reader.chosen_reader(r)) or {}).get("seconds"), "fields": fields,
            "usage": usage}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    model = config.CLOUD_MODEL
    if not shutil.which("claude"):
        sys.exit("Cloud column skipped: the `claude` command (Claude Code) is not installed.")
    if model not in PRICES:
        sys.exit(f"No checked price for {model}; add it to PRICES from the vendor's pricing page first.")
    price = PRICES[model]
    out_path = config.RESULTS / "predictions-cloud-test.jsonl"
    rows = data.load("test")
    prev = {}
    if out_path.exists():
        prev = {x["id"]: x for x in map(json.loads, open(out_path, encoding="utf-8"))}
    keep = {i: x for i, x in prev.items() if x["reader"] == reader.chosen_reader(data.by_id()[i])}
    todo = [r for r in rows if r["id"] not in keep]
    print(f"cloud ({model} via Claude Code): {len(keep)} done, {len(todo)} to run", flush=True)
    if not todo:
        return
    spend_usd = sum(_cost(x["usage"], price) for x in keep.values())
    results = dict(keep)
    with ThreadPoolExecutor(a.workers) as pool:
        for i, rec in enumerate(pool.map(lambda r: run_one(model, r), todo), 1):
            results[rec["id"]] = rec
            spend_usd += _cost(rec["usage"], price)
            print(f"{i:3d}/{len(todo)} {rec['id']:15s} {sum(x['correct'] for x in rec['fields'].values())}/"
                  f"{len(rec['fields'])}  {rec['seconds']:.1f}s  ${spend_usd:.4f} at list price", flush=True)
            if spend_usd >= config.CLOUD_BUDGET_USD:
                print(f"Stopping: ${spend_usd:.2f} reached the ${config.CLOUD_BUDGET_USD} budget.")
                break
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            if r["id"] in results:
                f.write(json.dumps(results[r["id"]], ensure_ascii=False) + "\n")
    recs = list(results.values())
    spend = {"model": model, "route": "Claude Code print mode (claude -p) on a subscription, no tools",
             "documents": len(recs), "input_tokens": sum(x["usage"]["input_tokens"] for x in recs),
             "output_tokens": sum(x["usage"]["output_tokens"] for x in recs),
             "usd_at_list_price": round(sum(_cost(x["usage"], price) for x in recs), 4),
             "claude_code_reported_usd": round(sum(x["usage"]["claude_code_cost_usd"] for x in recs), 4),
             "price": price}
    (config.RESULTS / "cloud_spend.json").write_text(json.dumps(spend, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps(spend, indent=2))


def _cost(u, price):
    return (u["input_tokens"] * price["input"] + u["output_tokens"] * price["output"]) / 1e6


if __name__ == "__main__":
    main()
