"""Step 3: prompt tuning with DSPy GEPA (train and validation documents only; never the test set).

One instruction per document type is tuned. The small model answers; the larger local model reads which
fields were wrong and what they should have been, and proposes better instructions.
Output: results/gepa_instructions.json and results/gepa_log.json
"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import dspy  # noqa: E402

from intake import compare, config, data, llm, program, reader, schema  # noqa: E402

VAL_PER_TYPE = 12   # GEPA scores every candidate on these; keep the budget sane


def examples(split):
    out = []
    for r in data.load(split):
        ex = dspy.Example(document_text=reader.text_for(r), doc_type=r["doc_type"], **r["gold"])
        out.append(ex.with_inputs("document_text", "doc_type"))
    return out


def metric(gold, pred, trace=None, pred_name=None, pred_trace=None):
    """Share of fields right. The feedback names each wrong field and the right value, for GEPA's reflection."""
    t = gold.doc_type
    notes, right = [], 0
    for f in schema.fields(t):
        got = getattr(pred, f, None)
        if compare.correct(t, f, gold[f], got):
            right += 1
        else:
            notes.append(f"{f}: answered {got!r}, should be {gold[f]!r}.")
    score = right / len(schema.fields(t))
    return dspy.Prediction(score=round(score, 3), feedback=" ".join(notes) or "All fields right.")


def main():
    llm.gpu_check()
    dspy.configure(lm=llm.dspy_lm(config.STUDENT), adapter=dspy.ChatAdapter())
    train = examples("train")
    rng = random.Random(config.SEED)
    val_all = examples("val")
    val = []
    for t in schema.DOC_TYPES:
        pool = [e for e in val_all if e.doc_type == t]
        val += rng.sample(pool, min(VAL_PER_TYPE, len(pool)))
    optimizer = dspy.GEPA(metric=metric, auto="light", num_threads=1, track_stats=True, seed=config.SEED,
                          reflection_lm=llm.dspy_lm(config.TEACHER, temperature=1.0, max_tokens=4000))
    tuned = optimizer.compile(program.Intake(), trainset=train, valset=val)
    instructions = {t: getattr(tuned, t).signature.instructions for t in schema.DOC_TYPES}
    config.RESULTS.mkdir(exist_ok=True)
    (config.RESULTS / "gepa_instructions.json").write_text(json.dumps(instructions, indent=2), encoding="utf-8",
                                                           newline="\n")
    r = tuned.detailed_results
    log = {"student": config.STUDENT, "reflection_model": config.TEACHER, "budget": "auto=light",
           "train_docs": len(train), "val_docs": len(val),
           "val_scores_per_candidate": list(r.val_aggregate_scores),
           "best_candidate": r.best_idx, "metric_calls": r.total_metric_calls}
    (config.RESULTS / "gepa_log.json").write_text(json.dumps(log, indent=2), encoding="utf-8", newline="\n")
    print(json.dumps(log, indent=2))


if __name__ == "__main__":
    main()
