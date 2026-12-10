"""The task: classify a document, then fill in its fields, with a confidence for every field.

The DSPy signatures here are what GEPA tunes and what the fine-tune learns. To get token probabilities for
the confidence score, documents are run by formatting DSPy's own prompt, calling Ollama directly, and
parsing the answer with DSPy's own parser, so tuned prompts and the fine-tune see exactly the same text.
"""
import json
import math
import re

import dspy

from . import compare, config, llm, schema

CLASSIFY_DOC = ("Read the text of a document that arrived at an insurance agency and say which kind it is: "
                "certificate (a certificate or letter showing someone's insurance is in force), declarations "
                "(a policy declarations page from an insurance company), or application (a request for new "
                "insurance from a business).")

EXTRACT_DOC = {
    "certificate": ("Read the text of a certificate of insurance that an insurance agency received, and fill in "
                    "the tracking-sheet fields. Text may come from a scan and contain OCR mistakes."),
    "declarations": ("Read the text of an insurance policy declarations page and fill in the tracking-sheet "
                     "fields. Text may come from a scan and contain OCR mistakes."),
    "application": ("Read the text of a new-business insurance application and fill in the tracking-sheet "
                    "fields. Text may come from a scan and contain OCR mistakes."),
}


def classify_signature(instructions=None):
    return dspy.Signature({
        "document_text": dspy.InputField(desc="text read from the document; layout may be jumbled"),
        "doc_type": dspy.OutputField(desc="one of: certificate, declarations, application")},
        instructions or CLASSIFY_DOC)


def extract_signature(doc_type, instructions=None):
    spec = {"document_text": dspy.InputField(desc="text read from the document; layout may be jumbled")}
    for f, (_, help_, _) in schema.FIELDS[doc_type].items():
        spec[f] = dspy.OutputField(desc=help_)
    return dspy.Signature(spec, instructions or EXTRACT_DOC[doc_type])


class Intake(dspy.Module):
    """Used for GEPA tuning: one predictor per document type (the right type is given while tuning)."""

    def __init__(self, instructions=None):
        super().__init__()
        instructions = instructions or {}
        self.certificate = dspy.Predict(extract_signature("certificate", instructions.get("certificate")))
        self.declarations = dspy.Predict(extract_signature("declarations", instructions.get("declarations")))
        self.application = dspy.Predict(extract_signature("application", instructions.get("application")))

    def forward(self, document_text, doc_type):
        return getattr(self, doc_type)(document_text=document_text)


def load_instructions(name):
    """Tuned instructions for a system, or None for the plain prompt."""
    if name == "gepa":
        return json.loads((config.RESULTS / "gepa_instructions.json").read_text(encoding="utf-8"))
    return None


# ---- running one document, with confidence ----

_ADAPTER = None


def adapter():
    global _ADAPTER
    if _ADAPTER is None:
        _ADAPTER = dspy.ChatAdapter()
    return _ADAPTER


def messages_for(signature, text):
    return adapter().format(signature, demos=[], inputs={"document_text": text})


def _field_spans(completion, names):
    """Character span of each field's answer in the raw completion ([[ ## field ## ]] blocks)."""
    heads = [(m.start(), m.end(), m.group(1)) for m in re.finditer(r"\[\[ ## (\w+) ## \]\]", completion)]
    spans = {}
    for i, (s, e, name) in enumerate(heads):
        end = heads[i + 1][0] if i + 1 < len(heads) else len(completion)
        if name in names:
            spans[name] = (e, end)
    return spans


_JSON_PAIR = re.compile(r'"(\w+)"\s*:\s*(?:"((?:[^"\\]|\\.)*)"|(null|true|false|-?[\d.,]+))')


def _json_spans(completion, names):
    """The same as _field_spans, for an answer written as JSON: span of each field's value."""
    spans = {}
    for m in _JSON_PAIR.finditer(completion):
        if m.group(1) in names and m.group(1) not in spans:
            g = 2 if m.group(2) is not None else 3
            spans[m.group(1)] = (m.start(g), m.end(g))
    return spans


def _parse_json_answer(completion, names):
    """DSPy's ChatAdapter falls back to JSON when an answer is not in [[ ## field ## ]] form, and GEPA was scored
    that way; do the same here so tuned instructions are judged as they were tuned."""
    out = {}
    for name, (a, b) in _json_spans(completion, names).items():
        v = completion[a:b]
        try:
            v = json.loads('"' + v + '"')
        except ValueError:
            pass
        out[name] = "" if v == "null" else v
    return out


def parse_answer(sig, out, names):
    """The one answer parser every system is scored with. Returns (values, parsed_ok, spans or None)."""
    try:
        return adapter().parse(sig, out), True, None
    except Exception:
        pass
    parsed = _parse_json_answer(out, names)
    if parsed:                                                      # answered in JSON (as DSPy accepts)
        return parsed, True, _json_spans(out, names)
    parsed = {n: out[a:b].strip() for n, (a, b) in _field_spans(out, names).items()}   # salvage what can be read
    return parsed, False, None


def token_confidence(completion, tokens, names, spans=None):
    """Lowest token probability inside each field's answer: the model's own doubt about that value."""
    if not tokens:
        return {}
    pos, starts = 0, []
    for tok, lp in tokens:
        starts.append((pos, pos + len(tok), lp))
        pos += len(tok)
    out = {}
    for name, (s, e) in (spans if spans is not None else _field_spans(completion, names)).items():
        lps = [lp for a, b, lp in starts if b > s and a < e and completion[max(a, s):min(b, e)].strip()]
        out[name] = round(math.exp(min(lps)), 4) if lps else None
    return out


def grounded(doc_type, field, value, text):
    """Does the answer actually appear in the text that was read? (A value made up by the model will not.)"""
    if compare.is_empty(value):
        return True
    k = schema.kind(doc_type, field)
    if k in ("yesno", "set", "enum", "int"):
        return True                                  # these are judgments, not copied text
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731
    t = norm(text)
    if k == "money":
        m = compare.money(value)
        if m is None:
            return False
        return any(compare.money(x.replace(",", "")) == m for x in re.findall(r"\d[\d,]*(?:\.\d\d)?", text))
    if k == "date":
        d = compare.date(value)
        cands = re.findall(r"\d{1,4}[/-]\d{1,2}[/-]\d{2,4}|[A-Z][a-z]{2,8}\.? \d{1,2}, \d{4}", text)
        return d is not None and any(compare.date(c) == d for c in cands)
    return norm(value) in t


def run(model, text, doc_type=None, instructions=None, classify_with=None):
    """Classify (unless doc_type is given) and extract. Returns a dict with per-field value and confidence."""
    instructions = instructions or {}
    secs = 0.0
    cls_conf = None
    if doc_type is None:
        sig = classify_signature(instructions.get("classify"))
        out, s, toks = llm.chat(classify_with or model, messages_for(sig, text), num_predict=40, logprobs=True)
        secs += s
        try:
            got = adapter().parse(sig, out)["doc_type"]
        except Exception:
            got = out
        doc_type = next((t for t in schema.DOC_TYPES if t in (got or "").lower()), "certificate")
        cls_conf = token_confidence(out, toks, ["doc_type"]).get("doc_type")
    sig = extract_signature(doc_type, instructions.get(doc_type))
    names = schema.fields(doc_type)
    out, s, toks = llm.chat(model, messages_for(sig, text), logprobs=True)
    secs += s
    parsed, ok, spans = parse_answer(sig, out, names)
    tconf = token_confidence(out, toks, names, spans)
    fields = {}
    for f in names:
        v = str(parsed.get(f) or "").strip()
        fields[f] = {"value": v, "token_conf": tconf.get(f), "grounded": grounded(doc_type, f, v, text),
                     "well_formed": compare.well_formed(doc_type, f, v)}
    return {"doc_type": doc_type, "class_conf": cls_conf, "parsed": ok, "fields": fields,
            "seconds": round(secs, 3), "raw": out}


def confidence(fv):
    """One number per field, 0-1. Token probability, halved if the value isn't in the text, 0 if malformed."""
    c = fv["token_conf"] if fv["token_conf"] is not None else 0.9
    if not fv["grounded"]:
        c *= 0.5
    if not fv["well_formed"]:
        c = 0.0
    return round(c, 4)
