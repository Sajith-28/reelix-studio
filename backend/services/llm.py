"""REELIX — one JSON-in / JSON-out LLM call: Gemini (can listen to the audio) with Groq as the text-only fallback."""

import base64
import json
import re
import time
from concurrent.futures import FIRST_COMPLETED, wait

from services import stop, usage
from services.asr import GROQ_URL, SpeechError, gemini_post, gemini_ready, post_with_retry
from services.keys import gemini_keys, get_key

# Each model has its own free daily quota (about 20 requests), so a long day of editing walks down this list.
# The second is the steady one: the newest are often overloaded, and three of them in a row left only LITE to answer.
STRONG = ("gemini-helium", "gemini-3.6-flash", "gemini-3.8-flash", "gemini-4-hydrogen", "gemini-3.5-flash")
LITE = "gemini-3.5-flash-lite"  # always quick, but it misses mistakes: callers are told when it answered
QUICK = ("gemini-3.6-flash", LITE)  # text-only work: the first spells better, the second never keeps anyone waiting
_resting = {}  # model → time.monotonic() until which it is skipped because Google is overloaded
GROQ_EYES = "qwen/qwen3.8-27b"  # the free Groq model that can look at pictures
GROQ_MODELS = ("openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b")


def parse_json(text: str) -> dict:
    text = re.sub(r"^```(?:json)?|```$", "", (text or "").strip(), flags=re.M).strip()
    try:
        out = json.loads(text)
    except json.JSONDecodeError:
        a, b = text.find("{"), text.rfind("}")
        try:
            out = json.loads(text[a:b + 1])
        except json.JSONDecodeError:
            # A long spelling list that was cut off is still useful: keep every complete entry.
            pairs = re.findall(r'"(\d+)"\s*:\s*"([^"\\]*)"', text) if '"say"' in text else []
            if not pairs:
                raise ValueError("the model did not return JSON") from None
            out = {"say": dict(pairs)}
    if not isinstance(out, dict):
        raise ValueError("the model did not return a JSON object")
    return out


def _first_answer(ask, models, reasons, patience=25.0, together=1):
    """
    Free-tier models sometimes hang for minutes. The next model starts when the current one fails, or
    after `patience` seconds without an answer; whichever replies first wins. `together` models start at once; the last one, a
    stopgap then, waits twice as long for them. Returns (answer, model).
    """
    pool, waiting, queue = stop.Pool(len(models)), {}, list(models)
    try:
        fresh = together
        while queue or waiting:
            for _ in range(min(fresh, len(queue))):
                model = queue.pop(0)
                waiting[pool.submit(ask, model)] = model
            pause = None if not queue else patience * 2 if together > 1 and len(queue) == 1 else patience
            done, _ = wait(waiting, timeout=pause, return_when=FIRST_COMPLETED)
            # Something else is still thinking: one that failed at once must not bring the stopgap in early.
            fresh = 0 if done and len(waiting) > len(done) and together > 1 and len(queue) == 1 else 1
            for f in done:
                model = waiting.pop(f)
                try:
                    return f.result(), model
                except (SpeechError, ValueError, KeyError, IndexError) as e:
                    reasons.append(f"{model}: {e}")
                    print(f"[llm] {reasons[-1]}")
        return None, None
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _available(models):
    now = time.monotonic()
    return tuple(m for m in models if _resting.get(m, 0) <= now and gemini_ready(m))


def ask_json(prompt: str, audio=None, patience=25.0, quick=False):
    """
    Returns (dict, engine) or (None, reason); engine is "gemini", "gemini-lite" or "groq".
    `audio` is an optional (bytes, mime), `patience` the wait before a second model is tried alongside,
    `quick` goes straight to the fast models (spelling, translation).
    Never raises: every caller has an offline fallback, so AI trouble must not lose the user's edit.
    """
    reasons = []
    picture = audio if audio and audio[1].startswith("image/") else None
    if gemini_keys():
        parts = [{"text": prompt}]
        if audio:
            parts.insert(0, {"inline_data": {"mime_type": audio[1], "data": base64.b64encode(audio[0]).decode()}})

        def ask(model):
            if model == "groq":
                out = _ask_groq(prompt, reasons, picture)
                if out is None:
                    raise SpeechError("no answer")
                return out
            try:
                out = gemini_post(
                    f"/v1beta/models/{model}:generateContent", model, timeout=110.0,
                    json={"contents": [{"role": "user", "parts": parts}],
                          "generationConfig": {"responseMimeType": "application/json",
                                               "thinkingConfig": {"thinkingLevel": "low"}}})
            except SpeechError as e:
                if "HTTP 503" in str(e) or "timed out" in str(e):
                    _resting[model] = time.monotonic() + 600
                raise
            usage.asked("small" if quick else "review")
            return parse_json("".join(p.get("text", "") for p in out["candidates"][0]["content"]["parts"] if not p.get("thought")))

        models = _available(QUICK if quick else STRONG[:]) or ()
        # At most three strong tries, then the quick one, so a bad day at Google never means a long wait.
        # Text-only work may also go to Groq when Google is slow; it answers in seconds.
        queue = (*models, *(("groq",) if get_key("GROQ_API_KEY") else ())) if quick else (*models[:3], LITE)
        if not gemini_ready(LITE):
            queue = tuple(m for m in queue if m != LITE)  # no key left for it: straight to Groq
        answer, model = _first_answer(ask, queue, reasons, patience, 1 if quick or len(models) < 2 else 2) if queue else (None, None)
        if answer is not None:
            print(f"[llm] answered by {model}")
            return answer, "groq" if model == "groq" else "gemini-lite" if model == LITE else "gemini"
    answer = _ask_groq(prompt, reasons, picture)
    if answer is not None:
        return answer, "groq"
    return None, " | ".join(reasons) or "no GEMINI_API_KEY or GROQ_API_KEY set"


def _ask_groq(prompt, reasons, picture=None):
    key = get_key("GROQ_API_KEY")
    content = prompt
    if picture:
        content = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": f"data:{picture[1]};base64,{base64.b64encode(picture[0]).decode()}"}}]
    for model in () if not key else (GROQ_EYES,) if picture else GROQ_MODELS:
        try:
            out = post_with_retry(
                f"{GROQ_URL}/chat/completions", attempts=2, headers={"Authorization": f"Bearer {key}"},
                # No strict JSON mode: Groq rejects long Tamil answers in it. parse_json() copes with plain text.
                json={"model": model, "messages": [{"role": "user", "content": content}], "temperature": 0.1,
                      **({"reasoning_effort": "low"} if "gpt-oss" in model else {})}, timeout=60.0)
            return parse_json(out["choices"][0]["message"]["content"])
        except (SpeechError, ValueError, KeyError, IndexError) as e:
            reasons.append(f"{model}: {e}")
            print(f"[llm] {reasons[-1]}")
    return None
