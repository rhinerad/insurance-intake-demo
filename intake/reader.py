"""Reading the text off a document. Three readers:

  pdf     the PDF's own text layer (digital documents only)
  ocr     RapidOCR, a classic OCR engine (runs on CPU)
  vision  a local vision model asked to type out the page (needs a GPU to be quick)

Every reader returns {"text": ..., "boxes": [{"text", "box": [x0, y0, x1, y1]}], "seconds": ...}. Box
coordinates are pixels on the page image shown in the review screen, so the screen can highlight where a
value came from. The vision reader returns no boxes; the review screen then uses the OCR boxes.
"""
import base64
import json
import time

from . import config

PAGE_DPI = 110          # digital pages are shown at this resolution (see generate_data.py)

_ocr = None


def display_image(rec):
    """Path (relative to data/) of the picture shown for a document."""
    return f"pages/{rec['id']}.png" if rec["quality"] == "digital" else rec["file"]


def read_pdf(path):
    import fitz

    t0 = time.perf_counter()
    doc = fitz.open(path)
    page = doc[0]
    s = PAGE_DPI / 72
    boxes = [{"text": w[4], "box": [round(w[0] * s), round(w[1] * s), round(w[2] * s), round(w[3] * s)]}
             for w in page.get_text("words")]
    doc.close()
    boxes = _merge_words(boxes)
    return {"text": lines_from_boxes(boxes), "boxes": boxes, "seconds": round(time.perf_counter() - t0, 3)}


def _merge_words(words, gap=14):
    """Join neighbouring words on one line into phrases, so a value like a company name is one box."""
    out = []
    for w in words:
        if out:
            last = out[-1]
            same_line = abs(last["box"][1] - w["box"][1]) < 4 and abs(last["box"][3] - w["box"][3]) < 4
            if same_line and 0 <= w["box"][0] - last["box"][2] < gap:
                last["text"] += " " + w["text"]
                last["box"] = [last["box"][0], min(last["box"][1], w["box"][1]), w["box"][2],
                               max(last["box"][3], w["box"][3])]
                continue
        out.append({"text": w["text"], "box": list(w["box"])})
    return out


def read_ocr(path):
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR
        _ocr = RapidOCR()
    t0 = time.perf_counter()
    result, _ = _ocr(str(path))
    boxes = []
    for quad, text, score in result or []:
        xs, ys = [p[0] for p in quad], [p[1] for p in quad]
        boxes.append({"text": text, "box": [round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))],
                      "score": round(float(score), 3)})
    return {"text": lines_from_boxes(boxes), "boxes": boxes, "seconds": round(time.perf_counter() - t0, 3)}


def lines_from_boxes(boxes):
    """Put OCR pieces back into reading order: group by line, then left to right."""
    items = sorted(boxes, key=lambda b: (b["box"][1] + b["box"][3]) / 2)
    lines = []
    for b in items:
        cy, h = (b["box"][1] + b["box"][3]) / 2, max(b["box"][3] - b["box"][1], 1)
        if lines and abs(lines[-1]["cy"] - cy) < 0.55 * h:
            lines[-1]["items"].append(b)
        else:
            lines.append({"cy": cy, "items": [b]})
    return "\n".join("   ".join(x["text"] for x in sorted(ln["items"], key=lambda b: b["box"][0])) for ln in lines)


VISION_PROMPT = ("Type out all the text on this page, top to bottom, one line of the page per line. Keep each label "
                 "next to its value and keep table rows on one line with cells separated by ' | '. For checkboxes "
                 "write [X] for checked and [ ] for empty. Include handwritten notes. Do not add anything else.")


def read_vision(path, model=None):
    from . import llm

    img = base64.b64encode(open(path, "rb").read()).decode()
    t0 = time.perf_counter()
    text, _ = llm.chat(model or config.VISION, [{"role": "user", "content": VISION_PROMPT, "images": [img]}],
                       num_predict=2500)
    return {"text": text.strip(), "boxes": [], "seconds": round(time.perf_counter() - t0, 3)}


def path_for(rec, reader):
    return config.TEXT / f"{rec['id']}.{reader}.json"


def load(rec, reader):
    p = path_for(rec, reader)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def chosen_reader(rec):
    """Which reader's text the pipeline uses for this document (decided on validation by choose_reader.py)."""
    if rec["quality"] == "digital":
        return "pdf"
    p = config.RESULTS / "reader_choice.json"
    choice = json.loads(p.read_text(encoding="utf-8"))["chosen"] if p.exists() else {}
    return choice.get(rec["quality"], "ocr")


def text_for(rec, reader=None):
    r = load(rec, reader or chosen_reader(rec))
    return r["text"] if r else ""


def boxes_for(rec):
    """Boxes for highlighting: the text layer for digital documents, OCR boxes otherwise."""
    r = load(rec, "pdf" if rec["quality"] == "digital" else "ocr")
    return r["boxes"] if r else []
