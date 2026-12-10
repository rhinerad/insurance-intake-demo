"""The tracking sheet: Excel (one tab per document type, plus the audit log) and CSV."""
import csv
import io

from . import compare, schema


def rows(queue, state):
    """One row per document: the current values (after any review), status and warnings."""
    out = {t: [] for t in schema.DOC_TYPES}
    for d in queue["documents"]:
        st = state.get(d["id"], {})
        vals = {}
        for f in d["fields"]:
            cur = st.get("fields", {}).get(f["field"], {}).get("value", f["value"])
            vals[f["field"]] = compare.normalize(d["doc_type"], f["field"], cur)
        out[d["doc_type"]].append({"document": d["id"], "status": "approved" if st.get("approved") else
                                   ("needs review" if any(f["unsure"] for f in d["fields"]) else "auto-accepted"),
                                   "approved_by": st.get("by", ""), **vals,
                                   "warnings": "; ".join(w["message"] for w in d["warnings"])})
    return out


def header(doc_type):
    return ["document", "status", "approved_by"] + schema.fields(doc_type) + ["warnings"]


def to_csv(queue, state):
    buf = io.StringIO()
    w = csv.writer(buf)
    for t, rs in rows(queue, state).items():
        w.writerow([f"# {schema.DOC_TYPE_LABEL[t]}"])
        w.writerow(header(t))
        for r in rs:
            w.writerow([r.get(h, "") for h in header(t)])
        w.writerow([])
    return buf.getvalue().encode("utf-8-sig")


def to_xlsx(queue, state, audit):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    wb.remove(wb.active)
    amber = PatternFill("solid", fgColor="FFF3CD")
    for t, rs in rows(queue, state).items():
        ws = wb.create_sheet(schema.DOC_TYPE_LABEL[t][:30])
        ws.append([schema.label(t, h) if h in schema.FIELDS[t] else h.replace("_", " ").title() for h in header(t)])
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rs:
            ws.append([r.get(h, "") for h in header(t)])
            if r["status"] == "needs review":
                for c in ws[ws.max_row]:
                    c.fill = amber
        ws.freeze_panes = "B2"
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(42, max(10, *(len(str(c.value or "")) for c in col)))
    ws = wb.create_sheet("Audit log")
    ws.append(["When", "Who", "Document", "Field", "Action", "Was", "Now"])
    for c in ws[1]:
        c.font = Font(bold=True)
    for a in audit:
        ws.append([a["at"], a["user"], a["doc"], a.get("field", ""), a["action"], a.get("old", ""), a.get("new", "")])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
