"""Turning saved predictions into office numbers: review threshold, no-touch documents, errors that got past
review, and the business warnings caught. Used by the scoreboard, the replay and the review-app queue.

The review step is simulated: a field under the confidence threshold goes to a person, who fixes it. So after
review, a field is wrong only if it was wrong AND confident (an error that got past review).
"""
import json
import statistics

from . import checks, compare, config, data

FLAG_KINDS = ["expiring_soon", "expired", "low_limit", "no_additional_insured", "bad_dates"]


def load(system, split):
    p = config.RESULTS / f"predictions-{system}-{split}.jsonl"
    if not p.exists():
        return None
    recs = [json.loads(x) for x in open(p, encoding="utf-8")]
    # Right or wrong is decided here, from the saved answer and the right answer, with the current comparer, so
    # one scorer applies to every system and split. A document read as the wrong type is wrong in every field.
    gold = {r["id"]: r for r in data.load(split)}
    for r in recs:
        g = gold[r["id"]]
        for f, fv in r["fields"].items():
            fv["correct"] = (r["predicted_type"] == r["doc_type"]
                             and compare.correct(r["doc_type"], f, g["gold"][f], fv["value"]))
    return recs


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


def review_stats(preds, t, always_check=()):
    """What a review setting means for a set of documents: share of fields and of documents a person looks at,
    and the wrong fields that pass unflagged. always_check: field kinds sent to a person whatever the confidence."""
    from . import schema
    nf = sum(len(r["fields"]) for r in preds)
    reviewed = escaped = touched = 0
    for r in preds:
        ok, hit = doc_conf_ok(r, t), False
        for f, fv in r["fields"].items():
            if not ok or fv["conf"] < t or schema.kind(r["doc_type"], f) in always_check:
                reviewed, hit = reviewed + 1, True
            elif not fv["correct"]:
                escaped += 1
        touched += hit
    n = len(preds)
    return {"fields_sent_to_review": round(100 * reviewed / nf, 1), "docs_touched": round(100 * touched / n, 1),
            "escaped_errors": escaped, "escaped_per_100_docs": round(100 * escaped / n, 1)}


STRICT_RULE = "no wrong field past review on the validation documents"


def choose_threshold_strict(val_preds, floor=0.0):
    """The strict setting: the lowest threshold with no error past review on validation. With 72 validation
    documents a target such as "2 per 100 documents" allows one error, which the loose setting already meets, so
    zero is the only stricter target the validation set can tell apart. 1.01 = every field goes to a person."""
    for t in sorted({fv["conf"] for r in val_preds for fv in r["fields"].values()} | {1.01}):
        if t >= floor and review_stats(val_preds, t)["escaped_errors"] == 0:
            return t
    return 1.01


def strict_threshold_for(system):
    if system in FIXED_THRESHOLD:
        return None                     # no validation runs: nothing to choose a stricter setting on
    val = load(system, "val")
    return choose_threshold_strict(val, floor=choose_threshold(val)) if val else None   # never looser


TRADEOFF_THRESHOLDS = [0.5, 0.7, 0.9, 0.95, 0.98, 0.99, 0.999]
ALWAYS_CHECK = ("date", "money", "code")      # dates, limits and policy numbers: the "always check" list


def tradeoff(system):
    """Fields reviewed against errors past review on the test documents, at a range of thresholds: for reading
    the trade-off only. No setting is chosen from this."""
    test = load(system, "test")
    if not test:
        return None
    t, _ = threshold_for(system)
    rows = [{"threshold": x, **review_stats(test, x)} for x in TRADEOFF_THRESHOLDS]
    return {"rows": rows, "always_check": {"kinds": list(ALWAYS_CHECK), "threshold": t,
                                           **review_stats(test, t, ALWAYS_CHECK)}}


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
    ts = strict_threshold_for(system)
    out["strict"] = ({"threshold": ts, "rule": STRICT_RULE, **review_stats(test, ts)} if ts is not None else None)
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
