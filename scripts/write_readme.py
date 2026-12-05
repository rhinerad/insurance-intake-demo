"""Step 9: write README.md from docs/README.template.md and the result files. Every number in the README comes
from here; none is typed in. Placeholders look like {{name}}; {{scoreboard}} is the whole results table.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from intake import config  # noqa: E402

SHORT = {"baseline": "plain small", "gepa": "prompt-tuned small", "lora": "fine-tuned small",
         "reference": "larger local", "cloud": "cloud"}


def values():
    sb = json.loads((config.RESULTS / "scoreboard.json").read_text(encoding="utf-8"))
    sysd = sb["systems"]
    v = {"scoreboard": (config.RESULTS / "scoreboard.md").read_text(encoding="utf-8").strip()}
    for s, b in sysd.items():
        for k in ("no_touch", "all_right", "field_accuracy", "escaped_errors", "escaped_per_100_docs",
                  "fields_sent_to_review", "median_seconds", "cost_per_1000", "documents", "threshold",
                  "unseen_layout_all_right", "classified_right", "fields_reviewed_per_doc",
                  "accepted_wrong_pct", "accepted_wrong_pct_val", "documents_val", "docs_with_escaped_error"):
            if b.get(k) is not None:
                v[f"{s}.{k}"] = b[k]
        for q, x in b["all_right_by_quality"].items():
            v[f"{s}.all_right.{q}"] = x
        for q, x in b["no_touch_by_quality"].items():
            v[f"{s}.no_touch.{q}"] = x
        for k, x in (b.get("strict") or {}).items():
            v[f"{s}.strict.{k}"] = x
        tr = (sb.get("tradeoff") or {}).get(s)
        if tr:
            for row in tr["rows"]:
                for k, x in row.items():
                    v[f"{s}.trade.{row['threshold']}.{k}"] = x
            for k, x in tr["always_check"].items():
                if not isinstance(x, list):
                    v[f"{s}.always.{k}"] = x
        for k, x in b["warnings"].items():
            if k != "per_kind":
                v[f"{s}.warnings.{k}"] = x
    if sb.get("reader"):
        for q in ("scan", "photo"):
            v[f"reader.{q}"] = sb["reader"]["chosen"][q]
            for name, m in sb["reader"]["measured"].get("val", {}).get(q, {}).items():
                v[f"reader.{q}.{name}.readable"] = m["values_readable"]
                v[f"reader.{q}.{name}.seconds"] = m["median_seconds"]
    lt = config.RESULTS / "lora_train.json"
    if lt.exists():
        v["lora.minutes"] = round(json.loads(lt.read_text())["runtime_s"] / 60, 1)
    gl = config.RESULTS / "gepa_log.json"
    if gl.exists():
        g = json.loads(gl.read_text())
        v["gepa.start"] = round(g["val_scores_per_candidate"][0], 2)
        v["gepa.best"] = round(max(g["val_scores_per_candidate"]), 2)
    sp = config.RESULTS / "cloud_spend.json"
    if sp.exists():
        v["cloud.spend"] = round(json.loads(sp.read_text())["usd_at_list_price"], 2)
    m = sb.get("manual_timing")
    if m:
        v.update({"manual.typed": m["typed_median_s"], "manual.reviewed": m["reviewed_median_s"],
                  "manual.typed_n": m["typed_n"], "manual.reviewed_n": m["reviewed_n"]})
    return v


def fmt(x):
    if isinstance(x, float):
        return (f"{x:,.2f}" if abs(x) < 10 else f"{x:,.1f}").rstrip("0").rstrip(".")
    return f"{x:,}" if isinstance(x, int) else str(x)


def main():
    v = values()
    tpl = (config.ROOT / "docs" / "README.template.md").read_text(encoding="utf-8")
    missing = []

    def sub(m):
        k = m.group(1)
        if k not in v:
            missing.append(k)
            return "n/a"
        return fmt(v[k])

    # blocks wrapped in <!-- if:key --> ... <!-- end:key --> appear only when that value exists
    tpl = re.sub(r"<!-- if:([\w.]+) -->\n?(.*?)<!-- end:\1 -->\n?", lambda m: m.group(2) if m.group(1) in v else "",
                 tpl, flags=re.S)
    out = re.sub(r"\{\{([\w.]+)\}\}", sub, tpl)
    (config.ROOT / "README.md").write_text(out, encoding="utf-8", newline="\n")
    print("wrote README.md" + (f" (missing values shown as n/a: {sorted(set(missing))})" if missing else ""))


if __name__ == "__main__":
    main()
