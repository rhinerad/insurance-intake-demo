"""Turning saved predictions into office numbers: review threshold, no-touch documents, errors that got past
review, and the business warnings caught. Used by the scoreboard, the replay and the review-app queue.

The review step is simulated: a field under the confidence threshold goes to a person, who fixes it. So after
review, a field is wrong only if it was wrong AND confident (an error that got past review).
"""
import json
import statistics

from . import checks, config, data

FLAG_KINDS = ["expiring_soon", "expired", "low_limit", "no_additional_insured", "bad_dates"]


def load(system, split):
    p = config.RESULTS / f"predictions-{system}-{split}.jsonl"
    if not p.exists():
        return None
    return [json.loads(x) for x in open(p, encoding="utf-8")]


def doc_conf_ok(rec, t):
    cc = rec.get("class_conf")
    return cc is None or cc >= t


def choose_threshold(val_preds, target=None):
    """Lowest confidence threshold where, on validation, at most `target` of the fields accepted without
    review are wrong. Lowest = the most fields go straight through. 1.01 means everything goes to review."""
    target = config.TARGET_ESCAPE_RATE if target is None else target
    items = [(fv["conf"], fv["correct"]) for r in val_preds for fv in r["fields"].values()]
    best = 1.01
    for t in sorted({round(c, 4) for c, _ in items}, reverse=True):
        acc = [ok for c, ok in items if c >= t]
        if acc and (len(acc) - sum(acc)) / len(acc) <= target:
            best = t
        elif acc:
            break
    return best


def final_values(rec, t, gold):
    """Values after the simulated review: flagged fields are corrected by the reviewer."""
    out = {}
    for f, fv in rec["fields"].items():
        out[f] = gold[f] if (fv["conf"] < t or not doc_conf_ok(rec, t)) else fv["value"]
    return out


# The cloud column runs on test documents only and gives no token probabilities, so its review rule is fixed
# in advance instead of tuned: confidence 0.9 means "value found in the text and well formed" (program.confidence).
FIXED_THRESHOLD = {"cloud": 0.9}


def threshold_for(system):
    if system in FIXED_THRESHOLD:
        return FIXED_THRESHOLD[system], "fixed rule"
    val = load(system, "val")
    return (choose_threshold(val), "validation") if val else (1.01, "none")


def accepted_wrong_pct(preds, t):
    acc = [fv for r in preds if doc_conf_ok(r, t) for fv in r["fields"].values() if fv["conf"] >= t]
    return round(100 * sum(not fv["correct"] for fv in acc) / len(acc), 2) if acc else None


def summarize(system, local_watts=320.0, usd_per_kwh=0.13, price=None):
    test = load(system, "test")
    if not test:
        return None
    t, src = threshold_for(system)
    gold = {r["id"]: r for r in data.load("test")}
    pct = lambda a, b: round(100 * a / b, 1) if b else None  # noqa: E731
    out = {"documents": len(test), "threshold": t, "threshold_from": src}
    by_q = {}
    for q in ("digital", "scan", "photo"):
        rs = [r for r in test if r["quality"] == q]
        by_q[q] = pct(sum(all(fv["correct"] for fv in r["fields"].values()) for r in rs), len(rs))
    out["all_right_by_quality"] = by_q
    out["all_right"] = pct(sum(all(fv["correct"] for fv in r["fields"].values()) for r in test), len(test))
    nf = sum(len(r["fields"]) for r in test)
    out["field_accuracy"] = pct(sum(fv["correct"] for r in test for fv in r["fields"].values()), nf)
    out["unseen_layout_all_right"] = pct(sum(all(fv["correct"] for fv in r["fields"].values())
                                             for r in test if r["unseen"]), sum(r["unseen"] for r in test))
    out["classified_right"] = pct(sum(r["predicted_type"] == r["doc_type"] for r in test), len(test))

    no_touch = [r for r in test if doc_conf_ok(r, t) and all(fv["conf"] >= t for fv in r["fields"].values())]
    out["no_touch"] = pct(len(no_touch), len(test))
    out["no_touch_by_quality"] = {q: pct(sum(1 for r in no_touch if r["quality"] == q),
                                         sum(1 for r in test if r["quality"] == q)) for q in by_q}
    escaped = [(r["id"], f) for r in test if doc_conf_ok(r, t)
               for f, fv in r["fields"].items() if fv["conf"] >= t and not fv["correct"]]
    out["escaped_errors"] = len(escaped)
    out["escaped_per_100_docs"] = round(100 * len(escaped) / len(test), 1)
    out["docs_with_escaped_error"] = pct(len({i for i, _ in escaped}), len(test))
    out["escaped_examples"] = escaped[:10]
    # Share of fields accepted without review that were wrong: the cut-off aims for at most the review target on
    # validation; the test figure shows whether that held on new documents.
    out["accepted_wrong_pct"] = accepted_wrong_pct(test, t)
    val = load(system, "val")
    out["accepted_wrong_pct_val"] = accepted_wrong_pct(val, t) if val else None
    out["documents_val"] = len(val) if val else None
    reviewed = sum(1 for r in test for fv in r["fields"].values() if fv["conf"] < t or not doc_conf_ok(r, t))
    out["fields_sent_to_review"] = pct(reviewed, nf)
    out["fields_reviewed_per_doc"] = round(reviewed / len(test), 2)

    # Business warnings: what the checks say on the reviewed values vs on the right values.
    caught = alarms = missed = 0
    per_kind = {k: {"caught": 0, "missed": 0, "false_alarms": 0} for k in FLAG_KINDS}
    for r in test:
        g = gold[r["id"]]
        want = set(checks.kinds(checks.run(r["doc_type"], g["gold"])))
        got = set(checks.kinds(checks.run(r["doc_type"], final_values(r, t, g["gold"]))))
        for k in FLAG_KINDS:
            if k in want and k in got:
                caught += 1
                per_kind[k]["caught"] += 1
            elif k in want:
                missed += 1
                per_kind[k]["missed"] += 1
            elif k in got:
                alarms += 1
                per_kind[k]["false_alarms"] += 1
    out["warnings"] = {"should_raise": caught + missed, "caught": caught, "missed": missed, "false_alarms": alarms,
                       "per_kind": per_kind}

    secs = [r["seconds"] + (r.get("read_seconds") or 0) for r in test]
    out["median_seconds"] = round(statistics.median(secs), 2)
    out["median_model_seconds"] = round(statistics.median(r["seconds"] for r in test), 2)
    if price:                                       # cloud: from logged token counts and the vendor's prices
        usage = [r.get("usage") or {} for r in test]
        cost = sum(u.get("input_tokens", 0) * price["input"] + u.get("output_tokens", 0) * price["output"]
                   for u in usage) / 1e6
        out["cost_per_1000"] = round(1000 * cost / len(test), 2)
        out["cost_basis"] = (f"token counts x API list price ({price['source']}); run through Claude Code, "
                             "whose scaffolding tokens are included, so slightly high")
    else:                                           # local: electricity only, stated assumptions
        kwh = local_watts / 1000 * sum(secs) / 3600
        out["cost_per_1000"] = round(1000 * kwh * usd_per_kwh / len(test), 2)
        out["cost_basis"] = (f"electricity only: {local_watts:.0f} W while working x {usd_per_kwh} $/kWh "
                             "(estimate; hardware not included)")
    return out
