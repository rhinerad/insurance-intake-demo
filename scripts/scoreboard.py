"""Step 6: the scoreboard (results/scoreboard.md + .json), the chart (docs/scoreboard.png) and the site card
(results/site_card.json). Every number comes from the saved prediction files; nothing is typed in by hand.

The time-saved estimate is shown only if docs/manual_timing.csv exists: one person timing themselves typing
sample documents in by hand ("typed") and checking them in the review screen ("reviewed").
"""
import csv
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from intake import config, scoring  # noqa: E402

SYSTEMS = {"baseline": "Plain small local model", "gepa": "Prompt-tuned small local (GEPA)",
           "lora": "Fine-tuned small local (LoRA)", "reference": "Larger local model (14B)",
           "cloud": "Cloud model"}
TICK = {"baseline": "Plain\nsmall", "gepa": "Prompt-\ntuned", "lora": "Fine-\ntuned", "reference": "Larger\nlocal",
        "cloud": "Cloud"}
SHORT = {"baseline": "Plain small", "gepa": "Prompt-tuned small", "lora": "Fine-tuned small",
         "reference": "Larger local", "cloud": "Cloud"}
COLORS = {"baseline": "#a8a8a8", "gepa": "#257de0", "lora": "#f47230", "reference": "#00b894", "cloud": "#f2a600"}
HEADLINE_SYSTEM = "lora"     # the system the review app and the site card use, if it has results


def manual_timing():
    p = config.ROOT / "docs" / "manual_timing.csv"
    if not p.exists():
        return None
    rows = list(csv.DictReader(open(p, encoding="utf-8")))
    typed = [float(r["seconds"]) for r in rows if r["mode"] == "typed"]
    reviewed = [float(r["seconds"]) for r in rows if r["mode"] == "reviewed"]
    if not typed or not reviewed:
        return None
    return {"typed_median_s": round(statistics.median(typed), 1), "typed_n": len(typed),
            "reviewed_median_s": round(statistics.median(reviewed), 1), "reviewed_n": len(reviewed),
            "note": "One person's timing on sample documents; an estimate, not a measured office result."}


def fmt(v, unit=""):
    if v is None:
        return "n/a"
    return f"{v:g}{unit}"


def main():
    board = {}
    for s in SYSTEMS:
        price = None
        if s == "cloud":
            sp = config.RESULTS / "cloud_spend.json"
            price = json.loads(sp.read_text())["price"] if sp.exists() else None
        v = scoring.summarize(s, price=price)
        if v:
            board[s] = v
    if not board:
        sys.exit("No predictions yet: run the evaluate steps first.")
    reader = json.loads((config.RESULTS / "reader_choice.json").read_text()) \
        if (config.RESULTS / "reader_choice.json").exists() else None
    out = {"systems": board, "labels": SYSTEMS, "reader": reader, "manual_timing": manual_timing(),
           "as_of": config.AS_OF.isoformat(), "requirements": config.REQUIRE,
           "review_target": f"at most {config.TARGET_ESCAPE_RATE:.0%} of confidently accepted fields wrong, on validation"}
    (config.RESULTS / "scoreboard.json").write_text(json.dumps(out, indent=2), encoding="utf-8", newline="\n")

    ss = list(board)
    n = board[ss[0]]["documents"]
    w = lambda s, k: board[s]["warnings"][k]  # noqa: E731
    rows = [
        ("Documents with every field right: digital PDF", lambda s: fmt(board[s]["all_right_by_quality"]["digital"], "%")),
        ("...office scan", lambda s: fmt(board[s]["all_right_by_quality"]["scan"], "%")),
        ("...phone photo", lambda s: fmt(board[s]["all_right_by_quality"]["photo"], "%")),
        ("...on a layout never seen in tuning", lambda s: fmt(board[s]["unseen_layout_all_right"], "%")),
        ("**Documents needing no human touch**", lambda s: f"**{fmt(board[s]['no_touch'], '%')}**"),
        ("Fields sent to a person for checking", lambda s: fmt(board[s]["fields_sent_to_review"], "%")),
        ("**Errors that got past review** (wrong, but marked confident)",
         lambda s: f"**{board[s]['escaped_errors']}** ({fmt(board[s]['escaped_per_100_docs'])} per 100 docs)"),
        ("Expiry, low-limit and other warnings caught", lambda s: f"{w(s, 'caught')} of {w(s, 'should_raise')}"),
        ("...false alarms", lambda s: str(w(s, "false_alarms"))),
        ("Document type recognized", lambda s: fmt(board[s]["classified_right"], "%")),
        ("Fields right before review", lambda s: fmt(board[s]["field_accuracy"], "%")),
        ("Seconds per document (median, reading + model)", lambda s: fmt(board[s]["median_seconds"], " s")),
        ("Running cost per 1,000 documents", lambda s: f"${board[s]['cost_per_1000']:,.2f}"),
    ]
    md = [f"Test set: {n} sample documents ({n // 3} each as digital PDF, office scan and phone photo), none used "
          "for tuning. Review threshold set on validation documents only.", "",
          "| | " + " | ".join(SYSTEMS[s] for s in ss) + " |", "|---|" + "---|" * len(ss)]
    for label, f in rows:
        md.append(f"| {label} | " + " | ".join(f(s) for s in ss) + " |")
    md += ["", "Cost basis: " + "; ".join(f"{SHORT[s]}: {board[s]['cost_basis']}" for s in ss) + "."]
    md += ["", "Warnings by kind (caught / missed / false alarms):", "",
           "| Warning | " + " | ".join(SHORT[s] for s in ss) + " |", "|---|" + "---|" * len(ss)]
    for k in scoring.FLAG_KINDS:
        md.append(f"| {k.replace('_', ' ')} | " + " | ".join(
            "{caught} / {missed} / {false_alarms}".format(**board[s]["warnings"]["per_kind"][k]) for s in ss) + " |")
    if reader:
        md += ["", "Readers for scans and photos (validation documents; values readable = right values found as "
                   "printed in the text):", "", "| Quality | Reader | Values readable | Seconds per page |",
               "|---|---|---|---|"]
        for q in ("scan", "photo"):
            for name, v in reader["measured"].get("val", {}).get(q, {}).items():
                chosen = " (chosen)" if reader["chosen"][q] == name else ""
                md.append(f"| {q} | {name}{chosen} | {v['values_readable']}% | {v['median_seconds']} |")
    if out["manual_timing"]:
        m = out["manual_timing"]
        md += ["", f"Time per document, one person's timing on sample documents (estimate): typing by hand "
                   f"{m['typed_median_s']} s (median of {m['typed_n']}); checking in the review screen "
                   f"{m['reviewed_median_s']} s (median of {m['reviewed_n']})."]
    (config.RESULTS / "scoreboard.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(md))
    chart(board, config.ROOT / "docs" / "scoreboard.png")
    site_card(board, out)


def chart(board, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ss = list(board)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10.5})
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.9), dpi=180, gridspec_kw={"width_ratios": [1.8, 1, 1]})

    def style(ax, title, sub, top):
        ax.set_ylim(0, top)
        ax.yaxis.grid(True, color="#e6e6e6", linewidth=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color("#bdbdbd")
        ax.tick_params(length=0, labelsize=9, colors="#444")
        ax.set_title(title + "\n", loc="left", fontsize=12, fontweight="bold", color="#191919")
        ax.text(0, 1.03, sub, transform=ax.transAxes, fontsize=8, color="#666")

    def label(ax, b, v, suffix, top):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + top * 0.012, f"{v:g}{suffix}", ha="center", va="bottom",
                fontsize=8, color="#191919")

    ax = axes[0]
    qs = ["digital", "scan", "photo"]
    width = 0.8 / len(ss)
    for i, s in enumerate(ss):
        for j, q in enumerate(qs):
            v = board[s]["all_right_by_quality"][q] or 0
            b = ax.bar(j + (i - (len(ss) - 1) / 2) * width, v, width * 0.92, color=COLORS[s],
                       label=SHORT[s] if j == 0 else None)[0]
            label(ax, b, v, "", 112)
    ax.set_xticks(range(3), ["Digital PDF", "Office scan", "Phone photo"])
    style(ax, "Documents with every field right", "% of test documents, before review, higher is better", 112)

    for ax, key, title, sub, suffix, top in [
            (axes[1], "no_touch", "No human touch needed", "% of documents with nothing flagged, higher is better",
             "%", 112),
            (axes[2], "escaped_per_100_docs", "Errors that got past review",
             "wrong fields marked confident, per 100 documents, lower is better", "", None)]:
        vals = [board[s][key] or 0 for s in ss]
        top = top or max(max(vals) * 1.25, 5)
        bars = ax.bar(range(len(ss)), vals, 0.66, color=[COLORS[s] for s in ss])
        for b, v in zip(bars, vals):
            label(ax, b, v, suffix, top)
        ax.set_xticks(range(len(ss)), [TICK[s] for s in ss], fontsize=8.5)
        style(ax, title, sub, top)
    n = board[ss[0]]["documents"]
    fig.suptitle(f"Insurance document intake: {n} held-out sample documents", x=0.01, ha="left", fontsize=14,
                 fontweight="bold", color="#191919")
    fig.text(0.01, 0.012, "Sample data generated by a script. Same test documents for every system; none were used "
             "for tuning. Review threshold chosen on validation documents.", fontsize=8.5, color="#666")
    fig.tight_layout(rect=(0, 0.035, 1, 0.88))
    # one legend for all three panels, in a row under the title, so it never covers a bar
    fig.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=COLORS[s]) for s in ss], labels=[SHORT[s] for s in ss],
               loc="upper left", bbox_to_anchor=(0.01, 0.925), ncol=len(ss), frameon=False, fontsize=9.5)
    path.parent.mkdir(exist_ok=True)
    fig.savefig(path, facecolor="white")


def site_card(board, out):
    s = HEADLINE_SYSTEM if HEADLINE_SYSTEM in board else list(board)[-1]
    b = board[s]
    card = {"title": "Insurance document intake",
            "description": ("Certificates, declarations pages and applications (digital, scanned or photographed) read "
                            "into the tracking sheet, with unsure fields sent to a person and expiry and low-limit "
                            "warnings."),
            "headline": f"{b['no_touch']:g}% of documents needed no human touch; "
                        f"{b['escaped_errors']} wrong field{'s' if b['escaped_errors'] != 1 else ''} got past review "
                        f"in {b['documents']} test documents",
            "headline_number": b["no_touch"], "headline_unit": "% of documents needed no human touch",
            "safety_number": b["escaped_errors"], "safety_unit": f"wrong fields past review in {b['documents']} documents",
            "system": SYSTEMS[s], "image": "docs/scoreboard.png", "recording": "docs/demo.gif",
            "replay": "results/replay/index.json", "sample_data": True}
    (config.RESULTS / "site_card.json").write_text(json.dumps(card, indent=2), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
