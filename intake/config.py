"""Settings, read from environment variables (see .env.example). Nothing secret lives here."""
import datetime as dt
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DOCS = DATA / "docs"        # the documents as they arrive: .pdf (digital), .jpg (scan, photo)
PAGES = DATA / "pages"      # one PNG per document for the review screen
TEXT = DATA / "text"        # what each reader got out of each document
RESULTS = ROOT / "results"

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")

# The small model being tuned (runs on an ordinary office PC), and its Hugging Face twin for the fine-tune.
STUDENT = os.environ.get("STUDENT_MODEL", "qwen2.5:1.5b")
STUDENT_HF = os.environ.get("STUDENT_HF_MODEL", "Qwen/Qwen2.5-1.5B-Instruct")
LORA_MODEL = os.environ.get("LORA_MODEL", "insurance-intake-lora")

# A bigger local model: proposes better prompts during tuning, and is the "larger local model" column.
TEACHER = os.environ.get("TEACHER_MODEL", "qwen3:14b")

# A local vision model, one of the two readers compared on scans and photos.
VISION = os.environ.get("VISION_MODEL", "qwen3.5:9b")

# One cloud model for the side-by-side column. Runs only with a key in .env and CLOUD_OK=1.
CLOUD_MODEL = os.environ.get("CLOUD_MODEL") or "claude-haiku-5-5"
CLOUD_BUDGET_USD = float(os.environ.get("CLOUD_BUDGET_USD", "10"))

SEED = int(os.environ.get("SEED", "7"))

# The day the sample documents "arrive". Expiry warnings count from here.
AS_OF = dt.date.fromisoformat(os.environ.get("AS_OF", "2026-12-01"))

# What the agency requires on certificates it receives (from SHARED_FACTS.md). Change to suit.
REQUIRE = {
    "expiry_warning_days": int(os.environ.get("EXPIRY_WARNING_DAYS", "30")),
    "gl_each_occurrence": float(os.environ.get("REQ_GL_OCC", "1000000")),
    "gl_aggregate": float(os.environ.get("REQ_GL_AGG", "2000000")),
    "auto_combined_single_limit": float(os.environ.get("REQ_AUTO_CSL", "1000000")),
    "additional_insured": True,
}

# Share of confidently accepted fields that may be wrong, when choosing the review threshold on validation.
TARGET_ESCAPE_RATE = float(os.environ.get("TARGET_ESCAPE_RATE", "0.01"))
