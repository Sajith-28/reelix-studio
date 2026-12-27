"""REELIX — API key lookup. Keys live only in .env / the environment, never in code or responses."""

import os
import re

from dotenv import load_dotenv

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def get_key(name: str) -> str:
    """Reads a key, re-reading .env so a newly pasted key works without a restart."""
    if not os.environ.get("REELIX_IGNORE_DOTENV"):
        for path in (os.path.join(_ROOT, ".env"), os.path.join(_ROOT, "backend", ".env")):
            if os.path.exists(path):
                load_dotenv(path, override=True)
                break
    value = os.getenv(name, "").strip().strip("'\"").strip()
    return "" if value.startswith("your_") else value


def gemini_keys() -> list:
    """Every Gemini key in .env: GEMINI_API_KEY, GEMINI_API_KEY_2 … _9 (or several in one line, separated by commas)."""
    found = []
    for name in ("GEMINI_API_KEY", *(f"GEMINI_API_KEY_{i}" for i in range(2, 10))):
        found += [k for k in re.split(r"[,;\s]+", get_key(name)) if k and not k.startswith("your_")]
    return list(dict.fromkeys(found))


def key_status() -> dict:
    """Which engines are usable — booleans only."""
    sarvam, gemini, groq = bool(get_key("SARVAM_API_KEY")), bool(gemini_keys()), bool(get_key("GROQ_API_KEY"))
    return {"sarvam": sarvam, "gemini": gemini, "groq": groq,
            "speech_ready": sarvam or gemini or groq, "ai_ready": gemini or groq}
