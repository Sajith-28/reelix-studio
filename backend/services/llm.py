"""
REELIX — JSON LLM calls with free-tier failover

complete_json() tries Gemini first (best Tamil, needs GEMINI_API_KEY), then the
Groq chat models. A model that is rate-limited, retired or returns bad JSON is
skipped, so running out of one free quota never breaks a job.
"""

import json
import os

import httpx

from services.groq_client import get_groq_api_key, load_env

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
# Best quality first; the -lite models have the larger free daily quota.
GEMINI_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-lite-latest"]
GROQ_MODELS = ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"]


class LLMUnavailable(RuntimeError):
    """No configured provider could answer."""


def get_gemini_api_key() -> str:
    load_env()
    return os.getenv("GEMINI_API_KEY", "").strip().strip("'\"").strip()


def gemini_error(resp: httpx.Response) -> str:
    try:
        return f"HTTP {resp.status_code}: {resp.json()['error']['message'][:300]}"
    except Exception:
        return f"HTTP {resp.status_code}"


def parse_json(text: str):
    """json.loads that tolerates ```json fences around the object."""
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.strip("`")
        t = t[4:] if t.lower().startswith("json") else t
    return json.loads(t)


def _gemini(model: str, key: str, system: str, user: str) -> dict:
    resp = httpx.post(
        f"{GEMINI_BASE}/{model}:generateContent",
        headers={"x-goog-api-key": key},
        json={
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
        },
        timeout=httpx.Timeout(90.0, connect=20.0),
    )
    if resp.status_code != 200:
        raise RuntimeError(gemini_error(resp))
    parts = resp.json()["candidates"][0]["content"]["parts"]
    return parse_json("".join(p.get("text", "") for p in parts if not p.get("thought")))


def _groq(model: str, system: str, user: str) -> dict:
    from services.groq_client import get_groq_client
    res = get_groq_client(timeout=60.0).chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        response_format={"type": "json_object"},
        temperature=0.1,
    )
    return parse_json(res.choices[0].message.content)


def complete_json(system: str, user: str) -> dict:
    """First provider answer that is a JSON object. Raises LLMUnavailable if none is."""
    attempts = []
    key = get_gemini_api_key()
    if key:
        preferred = os.getenv("GEMINI_MODEL", "").strip()
        models = ([preferred] if preferred else []) + [m for m in GEMINI_MODELS if m != preferred]
        attempts += [(m, lambda m=m: _gemini(m, key, system, user)) for m in models]
    if get_groq_api_key():
        attempts += [(m, lambda m=m: _groq(m, system, user)) for m in GROQ_MODELS]

    errors = []
    for model, call in attempts:
        try:
            data = call()
            if isinstance(data, dict):
                return data
            errors.append(f"{model}: not a JSON object")
        except Exception as exc:
            errors.append(f"{model}: {exc}")
            print(f"LLM notice — {errors[-1]}")
    raise LLMUnavailable("; ".join(errors) or "no GEMINI_API_KEY or GROQ_API_KEY configured")
