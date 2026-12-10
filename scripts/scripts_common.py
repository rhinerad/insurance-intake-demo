"""Shared bits for the step scripts."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_dotenv():
    """Read KEY=value lines from .env (if present) into the environment, without overriding what is set."""
    p = ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if v.strip():
                os.environ.setdefault(k.strip(), v.strip())
