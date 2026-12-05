"""Small helpers for talking to Ollama, and the shared-GPU guard."""
import atexit
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

from . import config


def chat(model, messages, temperature=0.0, num_predict=900, fmt=None, think=False, logprobs=False):
    """One Ollama chat call. Returns (text, seconds), or (text, seconds, token_logprobs) with logprobs=True."""
    USED_MODELS.add(model)
    body = {"model": model, "messages": messages, "stream": False, "think": think,
            "options": {"temperature": temperature, "num_predict": num_predict, "seed": config.SEED,
                        "num_ctx": 8192}}
    if fmt:
        body["format"] = fmt
    if logprobs:
        body["logprobs"] = True
    req = urllib.request.Request(config.OLLAMA_URL + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    for attempt in range(3):          # a server hiccup (HTTP 5xx, dropped connection) is retried, not scored
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=900) as r:
                out = json.load(r)
            break
        except (urllib.error.HTTPError, urllib.error.URLError, ConnectionError) as e:
            if attempt == 2 or (isinstance(e, urllib.error.HTTPError) and e.code < 500):
                raise
            time.sleep(5)
    secs = time.perf_counter() - t0
    text = out["message"]["content"]
    if logprobs:
        return text, secs, [(t["token"], t["logprob"]) for t in out.get("logprobs") or []]
    return text, secs


def dspy_lm(model, temperature=0.0, max_tokens=900):
    """A DSPy LM for an Ollama model. Thinking is off so every model answers the same way."""
    import dspy  # here, so the fine-tune Python (no DSPy) can still use this module

    USED_MODELS.add(model)

    return dspy.LM("ollama_chat/" + model, api_base=config.OLLAMA_URL, api_key="", temperature=temperature,
                   max_tokens=max_tokens, cache=False, think=False, num_ctx=8192)


# ---- the shared GPU ----
# One GPU is shared with other projects. Before a GPU job: refuse if another job holds the lock file or the
# card is busy; otherwise take the lock for the length of the job. GPU_LOCK_FILE="" turns the lock off.

BUSY = 75     # exit code meaning "GPU busy, try later" (EX_TEMPFAIL)
LOCK = os.environ.get("GPU_LOCK_FILE", str(config.ROOT.parent / "gpu.lock"))


# Other lock files to respect (read only, never written), separated by ";". Set locally, e.g. in your shell.
EXTRA_LOCKS = [x for x in os.environ.get("EXTRA_GPU_LOCKS", "").split(";") if x.strip()]
USED_MODELS = set()


def gpu_check(take_lock=True):
    for extra in EXTRA_LOCKS:
        if os.path.exists(extra):
            print(f"Another GPU lock exists ({extra}). Try again later.", file=sys.stderr)
            sys.exit(BUSY)
    if LOCK and os.path.exists(LOCK):
        try:
            held = json.load(open(LOCK, encoding="utf-8"))
        except (OSError, ValueError):
            held = {}
        if held.get("pid") == os.getpid():        # this job already holds it (a second step of the same job)
            return
        if held.get("pid") != os.getpid():        # held by someone else (even if stale): wait, never take over
            print(f"GPU lock is held ({held}). Do CPU work and try again later.", file=sys.stderr)
            sys.exit(BUSY)
    if shutil.which("nvidia-smi"):
        out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True).stdout.strip().splitlines()
        if out:
            util, mem = (int(x) for x in out[0].split(","))
            if util > 30 and not os.environ.get("GPU_FORCE"):
                print(f"GPU is busy ({util}% used, {mem} MiB) by another job. Try again when it is free.",
                      file=sys.stderr)
                sys.exit(BUSY)
    if take_lock and LOCK:
        try:                                # exclusive create; an existing lock is never overwritten or removed
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            print("GPU lock was just taken by another job. Try again later.", file=sys.stderr)
            sys.exit(BUSY)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"plan": 1, "project": "insurance-intake-demo", "pid": os.getpid(),
                       "started": dt.datetime.now().isoformat(timespec="seconds"),
                       "job": " ".join(sys.argv) + _expected_finish()}, f)
        atexit.register(_release)


def _expected_finish():
    """GPU_JOB_MINUTES=N (set by whoever starts a long job) adds the expected finish time to the lock."""
    try:
        mins = float(os.environ.get("GPU_JOB_MINUTES", ""))
    except ValueError:
        return ""
    end = dt.datetime.now() + dt.timedelta(minutes=mins)
    return f" (~{mins:.0f} min, expected to finish {end:%H:%M})"


def unload_models():
    """Ask Ollama to drop every model this job used (keep_alive 0), so the GPU is clean for the next job."""
    for m in sorted(USED_MODELS):
        try:
            req = urllib.request.Request(config.OLLAMA_URL + "/api/generate",
                                         data=json.dumps({"model": m, "keep_alive": 0}).encode(),
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=60).read()
        except Exception as e:                       # best effort; never block releasing the lock
            print(f"could not unload {m}: {e}", file=sys.stderr)


def _release():
    unload_models()
    try:
        if json.load(open(LOCK, encoding="utf-8")).get("pid") == os.getpid():
            os.remove(LOCK)
    except (OSError, ValueError):
        pass


def _alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(k32.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False
