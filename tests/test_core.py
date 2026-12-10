"""Quick checks of the parts that need no model: comparing answers, business checks, review threshold,
locating values on the page, and the review app's server. Run: python -m pytest tests (no GPU needed)."""
import json
import sys
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from intake import checks, compare, locate, scoring  # noqa: E402


def test_money_and_dates():
    assert compare.correct("certificate", "gl_each_occurrence", "1000000", "$1,000,000")
    assert compare.correct("certificate", "gl_each_occurrence", "1000000", "1M")
    assert not compare.correct("certificate", "gl_each_occurrence", "1000000", "$100,000")
    assert compare.correct("certificate", "gl_expiration_date", "2026-12-09", "12/09/2026")
    assert compare.correct("certificate", "gl_expiration_date", "2026-12-09", "December 9, 2026")
    assert not compare.correct("certificate", "gl_expiration_date", "2026-12-09", "2026-09-12")


def test_empty_and_sets():
    assert compare.correct("certificate", "auto_carrier", "", "none")
    assert not compare.correct("certificate", "auto_carrier", "Ironbridge Casualty Company", "")
    assert compare.correct("application", "requested_coverages", "general liability; umbrella",
                           "Umbrella, General Liability")
    assert not compare.correct("application", "requested_coverages", "general liability; umbrella",
                               "general liability")
    assert compare.correct("application", "contact_phone", "(865) 555-0142", "865-555-0142")
    # a right answer of "none" is an empty value: any way of saying empty is right, a name is not
    assert compare.correct("application", "prior_carrier", "none", "none")
    assert compare.correct("application", "prior_carrier", "none", "")
    assert not compare.correct("application", "prior_carrier", "none", "Stonecrop Mutual Insurance")


def test_names_ignore_punctuation_not_spelling():
    assert compare.correct("certificate", "insured", "Gullwing Drywall Inc.", "GULLWING DRYWALL")
    assert not compare.correct("certificate", "insured", "Gullwing Drywall Inc.", "GullwingDrywall")


def test_checks():
    vals = {"gl_expiration_date": "2026-12-20", "gl_effective_date": "2025-12-20", "gl_each_occurrence": "500000",
            "gl_aggregate": "2000000", "auto_expiration_date": "", "auto_combined_single_limit": "",
            "additional_insured": "no"}
    kinds = checks.kinds(checks.run("certificate", vals))
    assert kinds == ["expiring_soon", "low_limit", "no_additional_insured"]
    vals.update(gl_effective_date="2027-01-05", gl_each_occurrence="1000000", additional_insured="yes")
    assert checks.kinds(checks.run("certificate", vals)) == ["bad_dates", "expiring_soon"]


def test_threshold_respects_target():
    preds = [{"fields": {"a": {"conf": 0.99, "correct": True}, "b": {"conf": 0.98, "correct": True},
                         "c": {"conf": 0.6, "correct": False}, "d": {"conf": 0.5, "correct": True}}}] * 10
    t = scoring.choose_threshold(preds, target=0.0)
    assert 0.6 < t <= 0.98


def test_locate():
    boxes = [{"text": "Policy number: IBC-GL-1234567", "box": [1, 2, 3, 4]},
             {"text": "Each occurrence $1,000,000", "box": [5, 6, 7, 8]}]
    assert locate.find("certificate", "gl_policy_number", "IBC-GL-1234567", boxes) == [1, 2, 3, 4]
    assert locate.find("certificate", "gl_each_occurrence", "1000000", boxes) == [5, 6, 7, 8]
    assert locate.find("certificate", "insured", "Nothing Like It", boxes) is None


def test_answer_parser_reads_both_forms():
    from intake import program, schema

    sig = program.extract_signature("certificate")
    names = schema.fields("certificate")
    want = {n: "" for n in names}
    want.update(insured='Acme "A" Roofing', gl_aggregate="$2,000,000", additional_insured="yes")
    # The DSPy field-block form.
    blocks = "".join(f"[[ ## {n} ## ]]\n{v}\n\n" for n, v in want.items()) + "[[ ## completed ## ]]"
    vals, ok, spans = program.parse_answer(sig, blocks, names)
    assert ok and spans is None
    assert vals["insured"] == 'Acme "A" Roofing' and vals["gl_aggregate"] == "$2,000,000"
    # The same answer as JSON in a code fence (what tuned instructions led the small model to write).
    js = "```json\n" + json.dumps(want, indent=2) + "\n```"
    vals, ok, spans = program.parse_answer(sig, js, names)
    assert ok and vals == want
    assert js[slice(*spans["gl_aggregate"])] == "$2,000,000"
    conf = program.token_confidence(js, [(c, -0.01) for c in js], names, spans)
    assert conf["insured"] == round(2.718281828 ** -0.01, 4) and conf["auto_carrier"] is None
    # Neither form: not parsed, nothing invented.
    vals, ok, _ = program.parse_answer(sig, "I could not read this document.", names)
    assert not ok and vals == {}


def test_server_review_flow(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "app"))
    import server

    queue = {"system": "t", "threshold": 0.9, "as_of": "2026-12-01", "requirements": {
        "expiry_warning_days": 30, "gl_each_occurrence": 1e6, "gl_aggregate": 2e6,
        "auto_combined_single_limit": 1e6, "additional_insured": True},
        "documents": [{"id": "d1", "doc_type": "certificate", "type_label": "Certificate", "quality": "scan",
                       "image": "x.jpg", "reader": "ocr", "seconds": 1, "title": "Acme", "warnings": [],
                       "fields": [{"field": "insured", "label": "Insured", "kind": "text", "value": "Acme",
                                   "conf": 0.5, "unsure": True, "box": None},
                                  {"field": "gl_each_occurrence", "label": "GL", "kind": "money",
                                   "value": "500000", "conf": 0.99, "unsure": False, "box": None}]}]}
    monkeypatch.setattr(server, "REVIEW", tmp_path)
    server.QUEUE, server.DOCS = queue, {"d1": queue["documents"][0]}
    srv = server.Server(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            return 200, json.load(urllib.request.urlopen(req))
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    assert post("/api/doc/d1/accept", {"field": "insured"})[0] == 400          # no name: refused
    assert post("/api/doc/d1/approve", {"user": "Lena"})[0] == 400             # still a field to check
    code, doc = post("/api/doc/d1/edit", {"field": "insured", "value": "Acme Roofing", "user": "Lena"})
    assert code == 200 and doc["open"] == 0
    assert any(w["check"] == "low_limit" for w in doc["warnings"])
    assert post("/api/doc/d1/approve", {"user": "Lena"})[0] == 200
    log = [json.loads(x) for x in open(tmp_path / "audit_log.jsonl")]
    assert [x["action"] for x in log] == ["changed", "approved document"]
    assert log[0]["old"] == "Acme" and log[0]["new"] == "Acme Roofing" and log[0]["user"] == "Lena"
    srv.shutdown()
