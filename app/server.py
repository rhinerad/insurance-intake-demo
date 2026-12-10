"""The review screen. One command, no build step, nothing leaves the computer:

    python app/server.py            then open http://127.0.0.1:8642

Reads the in-tray from results/queue.json (scripts/build_queue.py). What reviewers accept or change is kept in
review/state.json, and every action is written to review/audit_log.jsonl (who, when, what it was, what it is).
Delete the review/ folder to start over.
"""
import argparse
import datetime as dt
import json
import mimetypes
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from intake import checks, export  # noqa: E402

STATIC = ROOT / "app" / "static"
DATA = ROOT / "data"
REVIEW = Path(os.environ.get("INTAKE_REVIEW_DIR") or ROOT / "review")
LOCK = threading.Lock()


class Server(ThreadingHTTPServer):
    allow_reuse_address = False      # on Windows, reuse would let two programs share a port silently
    daemon_threads = True


def load_queue():
    p = ROOT / "results" / "queue.json"
    if not p.exists():
        sys.exit("results/queue.json is missing: run `python scripts/build_queue.py` (or run_all.py) first.")
    return json.loads(p.read_text(encoding="utf-8"))


QUEUE = None
DOCS = {}


def state():
    p = REVIEW / "state.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_state(s):
    REVIEW.mkdir(exist_ok=True)
    (REVIEW / "state.json").write_text(json.dumps(s, indent=1), encoding="utf-8")


def audit(entry):
    REVIEW.mkdir(exist_ok=True)
    entry = {"at": dt.datetime.now().isoformat(timespec="seconds"), **entry}
    with open(REVIEW / "audit_log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def audit_entries():
    p = REVIEW / "audit_log.jsonl"
    return [json.loads(x) for x in open(p, encoding="utf-8")] if p.exists() else []


def view(doc, st):
    """A document as the screen shows it: current values, which still need a person, warnings on current values."""
    s = st.get(doc["id"], {})
    fields = []
    for f in doc["fields"]:
        fs = s.get("fields", {}).get(f["field"])
        fields.append({**f, "value": fs["value"] if fs else f["value"], "status": fs["status"] if fs else
                       ("open" if f["unsure"] else "auto"), "by": fs.get("by") if fs else None})
    values = {f["field"]: f["value"] for f in fields}
    open_n = sum(f["status"] == "open" for f in fields)
    status = "approved" if s.get("approved") else ("needs review" if open_n else
                                                    ("ready" if any(f["unsure"] for f in doc["fields"]) else "auto"))
    return {**doc, "fields": fields, "warnings": checks.run(doc["doc_type"], values), "open": open_n,
            "status": status, "approved_by": s.get("by")}


def dashboard(st):
    soon, low, waiting, other = [], [], [], []
    for d in QUEUE["documents"]:
        v = view(d, st)
        if v["status"] == "needs review":
            waiting.append({"id": d["id"], "title": d["title"], "type": d["type_label"], "open": v["open"]})
        for w in v["warnings"]:
            item = {"id": d["id"], "title": d["title"], "message": w["message"]}
            {"expiring_soon": soon, "expired": soon, "low_limit": low}.get(w["check"], other).append(item)
    return {"as_of": QUEUE["as_of"], "requirements": QUEUE["requirements"], "expiring": soon, "low_limits": low,
            "waiting": waiting, "other": other}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json", extra=None):
        if not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        st = state()
        if path == "/api/queue":
            items = [view(d, st) for d in QUEUE["documents"]]
            return self.send(200, [{k: v[k] for k in ("id", "title", "type_label", "doc_type", "quality", "status",
                                                      "open")} | {"warnings": len(v["warnings"])} for v in items])
        if path.startswith("/api/doc/"):
            d = DOCS.get(path.split("/")[-1])
            return self.send(200, view(d, st)) if d else self.send(404, {"error": "no such document"})
        if path == "/api/dashboard":
            return self.send(200, dashboard(st))
        if path == "/api/audit":
            return self.send(200, audit_entries()[-200:][::-1])
        if path == "/export.csv":
            return self.send(200, export.to_csv(QUEUE, st), "text/csv",
                             {"Content-Disposition": 'attachment; filename="tracking-sheet.csv"'})
        if path == "/export.xlsx":
            return self.send(200, export.to_xlsx(QUEUE, st, audit_entries()),
                             "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             {"Content-Disposition": 'attachment; filename="tracking-sheet.xlsx"'})
        if path.startswith("/data/"):
            f = (DATA / path[len("/data/"):]).resolve()
            base = DATA.resolve()
        else:
            f = (STATIC / (path.lstrip("/") or "index.html")).resolve()
            base = STATIC.resolve()
        if base not in f.parents or not f.is_file():
            return self.send(404, {"error": "not found"})
        return self.send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")

    def do_POST(self):
        path = urlparse(self.path).path
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        user = (body.get("user") or "").strip()[:60]
        if not user:
            return self.send(400, {"error": "Type your name first, so the log shows who checked it."})
        parts = path.strip("/").split("/")          # api/doc/<id>/<action>
        if len(parts) != 4 or parts[:2] != ["api", "doc"] or parts[2] not in DOCS:
            return self.send(404, {"error": "not found"})
        doc, action = DOCS[parts[2]], parts[3]
        with LOCK:
            st = state()
            s = st.setdefault(doc["id"], {"fields": {}})
            current = {f["field"]: f["value"] for f in view(doc, st)["fields"]}
            if action in ("accept", "edit"):
                field = body.get("field")
                if field not in current:
                    return self.send(400, {"error": "unknown field"})
                new = current[field] if action == "accept" else str(body.get("value", "")).strip()
                s["fields"][field] = {"value": new, "status": "accepted" if action == "accept" else "changed",
                                      "by": user}
                audit({"user": user, "doc": doc["id"], "field": field, "action": "accepted" if action == "accept"
                       else "changed", "old": current[field], "new": new})
            elif action == "approve":
                if view(doc, st)["open"]:
                    return self.send(400, {"error": "Some fields still need checking."})
                s.update({"approved": True, "by": user})
                audit({"user": user, "doc": doc["id"], "action": "approved document"})
            elif action == "reopen":
                s.update({"approved": False, "by": None})
                audit({"user": user, "doc": doc["id"], "action": "reopened document"})
            else:
                return self.send(404, {"error": "unknown action"})
            save_state(st)
            return self.send(200, view(doc, st))


def main():
    global QUEUE, DOCS
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8642)
    ap.add_argument("--open", action="store_true", help="open the browser")
    a = ap.parse_args()
    QUEUE = load_queue()
    DOCS = {d["id"]: d for d in QUEUE["documents"]}
    try:
        srv = Server(("127.0.0.1", a.port), Handler)
    except OSError:
        sys.exit(f"Port {a.port} is in use by another program. Try: python app/server.py --port 8643")
    url = f"http://127.0.0.1:{a.port}"
    print(f"Review screen running at {url}  (Ctrl+C to stop)", flush=True)
    if a.open:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
