"""Find where on the page a value came from, so the review screen can highlight it."""
import difflib
import re

from . import compare, schema


def _n(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def find(doc_type, field, value, boxes):
    """Best box for a value, or None. Boxes come from the PDF text layer or OCR (reader.boxes_for)."""
    if compare.is_empty(value) or not boxes:
        return None
    k = schema.kind(doc_type, field)
    if k == "yesno":
        hints = ["additional insured", "addl insd", "losses", "claims"]
        for b in boxes:
            if any(h.replace(" ", "") in _n(b["text"]) for h in hints):
                return b["box"]
        return None
    target = _n(value)
    best, best_score = None, 0.0
    for b in boxes:
        t = _n(b["text"])
        if not t:
            continue
        if k == "money":
            m = compare.money(value)
            nums = [compare.money(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d\d)?", b["text"])]
            score = 1.0 if m is not None and m in nums else 0.0
        elif k == "date":
            d = compare.date(value)
            cands = re.findall(r"\d{1,4}[/-]\d{1,2}[/-]\d{2,4}|[A-Z][a-z]{2,8}\.? \d{1,2}, \d{4}", b["text"])
            score = 1.0 if d and any(compare.date(c) == d for c in cands) else 0.0
        elif target and target in t:
            score = 0.9 + 0.1 * len(target) / len(t)
        else:
            score = difflib.SequenceMatcher(None, target, t).ratio() * 0.9
        if score > best_score:
            best, best_score = b["box"], score
    return best if best_score >= 0.6 else None
