"""Comparing an answer with the right one, by field kind. Also normalizes answers for export."""
import datetime as dt
import re

from . import schema

EMPTY = ("", "none", "n a", "na", "null", "empty", "not applicable", "no auto", "not listed")


def text(v):
    v = (v or "").strip().lower().replace("&", " and ")
    v = re.sub(r"[^\w\s]", " ", v)
    v = re.sub(r"\b(llc|inc|co|company|corp|corporation|ltd)\b", " ", v)
    return " ".join(v.split())


def is_empty(v):
    return text(v) in EMPTY


def money(v):
    if v is None:
        return None
    s = str(v).lower().replace(",", "").replace("$", "").replace("usd", "").strip()
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*(k|m|million|thousand)?", s)
    if not m:
        return None
    x = float(m.group(1))
    x *= {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6}.get(m.group(2) or "", 1)
    return round(x, 2)


def integer(v):
    m = re.fullmatch(r"\s*(\d+)\s*(years?|yrs?|employees)?\s*", str(v or "").lower())
    return int(m.group(1)) if m else None


DATE_FORMATS = ["%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y",
                "%d %B %Y", "%Y/%m/%d"]


def date(v):
    s = (v or "").strip().replace("Sept", "Sep").replace(".", "")
    for f in DATE_FORMATS:
        try:
            return dt.datetime.strptime(s, f).date().isoformat()
        except ValueError:
            pass
    return None


def yesno(v):
    t = text(v)
    if t in ("yes", "y", "true", "x yes", "yes x"):
        return "yes"
    if t in ("no", "n", "false", "x no", "no x", "none"):
        return "no"
    return None


def coverage_set(v):
    parts = [text(p) for p in re.split(r"[;,\n]|\band\b", v or "")]
    out = set()
    for p in parts:
        if not p:
            continue
        for c in schema.COVERAGES:
            if text(c) in p or p in text(c):
                out.add(c)
                break
    return out


def digits(v):
    return re.sub(r"\D", "", v or "")


def address(v):
    t = text(v)
    for a, b in [("street", "st"), ("road", "rd"), ("avenue", "ave"), ("drive", "dr"), ("lane", "ln"),
                 ("parkway", "pkwy"), ("suite", "ste"), ("tennessee", "tn"), ("court", "ct"), ("boulevard", "blvd")]:
        t = re.sub(rf"\b{a}\b", b, t)
    return t.replace(" ", "")


def code(v):
    return re.sub(r"[^A-Z0-9]", "", (v or "").upper())


def correct(doc_type, field, gold, got):
    k = schema.kind(doc_type, field)
    if gold in ("", None) or is_empty(gold):         # e.g. prior carrier "none": any way of saying empty is right
        return is_empty(got)
    if is_empty(got):
        return False
    if k == "money":
        return money(got) is not None and money(got) == money(gold)
    if k == "int":
        return integer(got) is not None and integer(got) == int(gold)
    if k == "date":
        return date(got) == gold
    if k == "yesno":
        return yesno(got) == gold
    if k == "set":
        return coverage_set(got) == set(gold.split("; "))
    if k == "phone":
        return digits(got)[-10:] == digits(gold)[-10:]
    if k == "code":
        return code(got) == code(gold)
    if k == "address":
        return address(got) == address(gold)
    if k == "enum":
        return text(got) == text(gold)
    return text(got) == text(gold)


def well_formed(doc_type, field, got):
    """Could this answer go straight into the tracking sheet? Empty is allowed; wrong shapes are not."""
    if is_empty(got):
        return True
    k = schema.kind(doc_type, field)
    return {"money": lambda: money(got) is not None, "int": lambda: integer(got) is not None,
            "date": lambda: date(got) is not None, "yesno": lambda: yesno(got) is not None,
            "set": lambda: bool(coverage_set(got)), "phone": lambda: len(digits(got)) >= 10,
            "enum": lambda: text(got) in [text(p) for p in schema.POLICY_TYPES]}.get(k, lambda: True)()


def normalize(doc_type, field, got):
    """The value as it goes into the spreadsheet."""
    if is_empty(got):
        return ""
    k = schema.kind(doc_type, field)
    try:
        if k == "money" and money(got) is not None:
            return money(got)
        if k == "int" and integer(got) is not None:
            return integer(got)
        if k == "date" and date(got):
            return date(got)
        if k == "yesno" and yesno(got):
            return yesno(got)
        if k == "set" and coverage_set(got):
            return "; ".join(c for c in schema.COVERAGES if c in coverage_set(got))
    except (TypeError, ValueError):
        pass
    return (got or "").strip()
