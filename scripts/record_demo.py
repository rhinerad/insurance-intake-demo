"""Record the ~90-second walkthrough of the review screen: docs/demo.mp4 and docs/demo.gif.

Starts the review app on a spare port with an empty review folder (nothing of a real reviewer's work is
touched), drives it with Playwright like a person would, and converts the video with ffmpeg.
Needs: pip install playwright, Google Chrome installed, and ffmpeg on PATH (no browser download).

  python scripts/record_demo.py
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8659
W, H = 1440, 900
PACE = 1.55     # caption time multiplier: the walkthrough should run about 90 seconds


def caption(page, text, secs=2.6):
    """A plain caption bar at the bottom of the screen, so the recording explains itself without sound."""
    page.evaluate("""t => { let c = document.getElementById('__cap');
        if (!c) { c = document.createElement('div'); c.id = '__cap'; document.body.appendChild(c);
          Object.assign(c.style, {position:'fixed', left:'50%', bottom:'26px', transform:'translateX(-50%)',
            background:'rgba(20,24,30,.92)', color:'#fff', padding:'12px 22px', borderRadius:'10px',
            font:'600 19px Segoe UI, sans-serif', zIndex: 99, maxWidth:'80%', textAlign:'center'}); }
        c.textContent = t; }""", text)
    page.wait_for_timeout(int(secs * PACE * 1000))


def pick_doc(queue):
    """A scanned or photographed certificate that has unsure fields and a warning: the most telling example."""
    def score(d):
        unsure = sum(f["unsure"] for f in d["fields"])
        return (d["doc_type"] == "certificate", d["quality"] != "digital", 0 < unsure <= 4, bool(d["warnings"]))
    return max(queue["documents"], key=score)


def main():
    from playwright.sync_api import sync_playwright

    queue = json.loads((ROOT / "results" / "queue.json").read_text(encoding="utf-8"))
    doc = pick_doc(queue)
    gold = gold_for(doc["id"])
    review = Path(tempfile.mkdtemp(prefix="intake-review-"))
    env = {**os.environ, "INTAKE_REVIEW_DIR": str(review)}
    srv = subprocess.Popen([sys.executable, "app/server.py", "--port", str(PORT)], cwd=ROOT, env=env)
    vid_dir = Path(tempfile.mkdtemp(prefix="intake-video-"))
    try:
        time.sleep(2)
        with sync_playwright() as p:
            b = p.chromium.launch(channel="chrome")       # the installed Chrome; no browser download
            ctx = b.new_context(viewport={"width": W, "height": H}, accept_downloads=True)
            page = ctx.new_page()
            # Chrome's own screencast (no extra download): a frame arrives whenever the screen changes.
            frames = []
            cdp = ctx.new_cdp_session(page)

            def on_frame(params):
                frames.append((time.perf_counter(), base64.b64decode(params["data"])))
                cdp.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})

            cdp.on("Page.screencastFrame", on_frame)
            cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 85, "maxWidth": W, "maxHeight": H})
            page.goto(f"http://127.0.0.1:{PORT}/")
            page.wait_for_timeout(1500)
            caption(page, "Certificates, declarations pages and applications arrive by email, scanner and phone.", 3.5)
            caption(page, "The assistant has already read each one. Left: the in-tray. Amber = needs a person.", 3.5)
            page.fill("#user", "Lena Hutchins")
            page.wait_for_timeout(600)
            page.click(f'#docs li[data-id="{doc["id"]}"]') if page.query_selector(f'#docs li[data-id="{doc["id"]}"]') \
                else page.evaluate(f'openDoc("{doc["id"]}")')
            page.wait_for_timeout(1200)
            caption(page, f"A {doc['quality']} of a certificate. The page is on the left, the fields it read on the right.", 3.5)
            caption(page, "Click a field and its source lights up on the page.", 1.5)
            for f in [f for f in doc["fields"] if f["box"] and not f["unsure"]][:2]:
                page.click(f'.f[data-f="{f["field"]}"]')
                page.wait_for_timeout(1400)
            unsure = [f for f in doc["fields"] if f["unsure"]]
            caption(page, ("The one field it was not sure about is amber. Check it against the page." if len(unsure) == 1
                           else f"The {len(unsure)} fields it was not sure about are amber. Check each against the page."),
                    3.5)
            for i, f in enumerate(unsure):
                page.click(f'.f[data-f="{f["field"]}"]')
                page.wait_for_timeout(1500)
                if i == 0 and f["kind"] in ("text", "code", "date", "money"):
                    caption(page, "This one needs a fix: Change, type the right value, Save.", 2.0)
                    page.click('[data-act="change"]')
                    page.wait_for_timeout(500)
                    page.fill("#edit", "")
                    page.type("#edit", gold.get(f["field"]) or f["value"], delay=70)
                    page.wait_for_timeout(500)
                    page.click("#save")
                else:
                    caption(page, "This one is right: Accept.", 1.4)
                    page.click('[data-act="accept"]')
                page.wait_for_timeout(1000)
            if doc["warnings"]:
                caption(page, "Warnings come from plain rules, not AI: expiring soon, limits below what you require.", 4)
            caption(page, "Nothing left to check, so Approve sends it to the tracking sheet.", 2.5)
            page.click("#approve")
            page.wait_for_timeout(2200)
            page.click('.tabs button[data-tab="dash"]')
            page.wait_for_timeout(1200)
            caption(page, "The dashboard: certificates expiring, limits too low, documents waiting for a person.", 5)
            page.click('.tabs button[data-tab="log"]')
            page.wait_for_timeout(1000)
            caption(page, "Every accept, change and approval is logged with who did it and what it was before.", 5)
            caption(page, "Export to Excel or CSV at any time; the log is a tab in the workbook.", 3.5)
            page.mouse.move(1290, 30)
            page.wait_for_timeout(1500)
            caption(page, "Sample data. Runs on one office PC; nothing leaves the building.", 4)
            cdp.send("Page.stopScreencast")
            end = time.perf_counter()
            ctx.close()
            b.close()
        # Frames to a video: each frame is shown until the next one arrived.
        lines = []
        for i, (t, jpg) in enumerate(frames):
            f = vid_dir / f"f{i:05d}.jpg"
            f.write_bytes(jpg)
            nxt = frames[i + 1][0] if i + 1 < len(frames) else end
            lines += [f"file '{f.as_posix()}'", f"duration {max(nxt - t, 0.04):.3f}"]
        lines.append(f"file '{(vid_dir / f'f{len(frames) - 1:05d}.jpg').as_posix()}'")
        (vid_dir / "list.txt").write_text(chr(10).join(lines) + chr(10), encoding="utf-8")
        docs = ROOT / "docs"
        docs.mkdir(exist_ok=True)
        ff = shutil.which("ffmpeg") or "ffmpeg"
        subprocess.run([ff, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(vid_dir / "list.txt"),
                        "-vf", "fps=25,scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-crf", "26", "-preset", "slow", "-movflags", "+faststart", str(docs / "demo.mp4")], check=True)
        subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(docs / "demo.mp4"), "-vf",
                        "fps=8,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=bayer",
                        str(docs / "demo.gif")], check=True)
        print("wrote docs/demo.mp4 and docs/demo.gif")
    finally:
        srv.terminate()
        shutil.rmtree(review, ignore_errors=True)
        shutil.rmtree(vid_dir, ignore_errors=True)


def gold_for(doc_id):
    for line in open(ROOT / "data" / "all.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if r.get("id") == doc_id:
            return r["gold"]
    return {}


if __name__ == "__main__":
    main()
