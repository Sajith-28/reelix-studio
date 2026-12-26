"""
REELIX — Verbatim speech-to-text with real word timings

Returns what was *said*, in the language it was said in (Tamil script for Tamil
words), as [{"word", "start", "end"}]. Everything downstream — Tanglish, the
stammer cutter, karaoke — depends on these being the true spoken words, so
nothing is translated at this stage.

Engines:
  gemini  gemini-transcribe-1, VERBATIM mode: keeps stammers, repeats and
          fillers, and handles Tamil + English in one sentence.
  groq    whisper-large-v3 word timestamps. Fast, but Whisper tidies speech up,
          so it drops some stammers (rough_cut flags the leftover sound).
"""

import base64
import os
import re
import subprocess

import httpx

from services.audio import get_ffmpeg_bin
from services.groq_client import get_groq_api_key
from services.llm import GEMINI_BASE, gemini_error, get_gemini_api_key

GEMINI_STT_MODEL = "gemini-transcribe-1"
MAX_UPLOAD_BYTES = 14 * 1024 * 1024  # base64 grows it by a third; stays under the 20 MB inline limit

LANGUAGE_CODES = {
    "tamil": ["ta-IN", "en-IN"], "tanglish": ["ta-IN", "en-IN"], "english": ["en-IN"],
    "hindi": ["hi-IN", "en-IN"], "malayalam": ["ml-IN", "en-IN"], "telugu": ["te-IN", "en-IN"],
    "kannada": ["kn-IN", "en-IN"], "bengali": ["bn-IN", "en-IN"], "arabic": ["ar"], "french": ["fr"],
    "spanish": ["es"], "german": ["de"], "japanese": ["ja"], "chinese": ["zh"],
}

# Whisper copies the style of its prompt: mixed Tamil/English spelling with
# hesitations left in. Groq rejects prompts over 896 characters.
WHISPER_TAMIL_PROMPT = (
    "ம்ம்... அது வந்து, வந்து நம்ம video-ல என்ன பாக்க போறோம்னா, so basically இந்த editing tips தான். "
    "நா- நான் சொல்றேன், actually ரொம்ப easy-ஆ இருக்கும். Super-ஆ content பண்ணலாம், guys!"
)


class TranscriptionError(RuntimeError):
    pass


def spoken_key(spoken_language: str) -> str:
    """'Tamil + English (Tanglish)' → 'tanglish'; '' for auto detect."""
    s = (spoken_language or "").lower()
    if "auto" in s:
        return ""
    if "tanglish" in s:
        return "tanglish"
    return re.split(r"[^a-z]", s.strip())[0]


def compress_for_upload(wav_path: str) -> tuple:
    """(bytes, mime, filename): lossless FLAC, or MP3 when a long recording would not fit."""
    base = os.path.splitext(wav_path)[0]
    for ext, mime, args in (("flac", "audio/flac", []), ("mp3", "audio/mpeg", ["-b:a", "48k"])):
        out = f"{base}_stt.{ext}"
        try:
            r = subprocess.run([get_ffmpeg_bin(), "-y", "-v", "error", "-i", wav_path, *args, out],
                               capture_output=True)
            if r.returncode == 0:
                with open(out, "rb") as fh:
                    data = fh.read()
                if len(data) <= MAX_UPLOAD_BYTES:
                    return data, mime, os.path.basename(out)
        finally:
            if os.path.exists(out):
                os.remove(out)
    raise TranscriptionError("The recording is too long for the free transcription tier. Split it into parts under 40 minutes.")


def _seconds(offset) -> float | None:
    """'1.230s' (google-duration) → 1.23"""
    if offset is None:
        return None
    try:
        return float(str(offset).rstrip("s"))
    except ValueError:
        return None


def clean_words(raw: list) -> list:
    """Sorted, non-empty words with sane, non-overlapping times."""
    words = []
    for w in raw:
        text = (w.get("word") or "").strip()
        start, end = w.get("start"), w.get("end")
        if text and start is not None and end is not None:
            words.append({"word": text, "start": max(0.0, float(start)), "end": float(end)})
    words.sort(key=lambda w: w["start"])
    for i, w in enumerate(words):
        nxt = words[i + 1]["start"] if i + 1 < len(words) else None
        w["end"] = max(w["end"], w["start"] + 0.04)
        if nxt is not None and w["end"] > nxt:
            w["end"] = max(w["start"] + 0.02, nxt)
        w["start"], w["end"] = round(w["start"], 3), round(w["end"], 3)
    return words


def parse_gemini(payload: dict) -> dict:
    raw, langs = [], []
    for cand in payload.get("candidates", []):
        for part in (cand.get("content") or {}).get("parts", []):
            tr = part.get("audioTranscription") or {}
            if tr.get("languageCode"):
                langs.append(tr["languageCode"])
            for w in tr.get("words", []):
                # Protobuf JSON omits zero values, so a word at 0s has no startOffset.
                raw.append({"word": w.get("word"), "start": _seconds(w.get("startOffset", "0s")),
                            "end": _seconds(w.get("endOffset"))})
    return {"words": clean_words(raw), "language": max(set(langs), key=langs.count) if langs else ""}


def transcribe_gemini(audio: tuple, language: str, vocabulary: list) -> dict:
    data, mime, _ = audio
    config = {"mode": "VERBATIM", "wordTimestamp": True}
    if language in LANGUAGE_CODES:
        config["languageCodes"] = LANGUAGE_CODES[language]
    if vocabulary:
        config["customVocabulary"] = vocabulary[:200]
    resp = httpx.post(
        f"{GEMINI_BASE}/{GEMINI_STT_MODEL}:generateContent",
        headers={"x-goog-api-key": get_gemini_api_key()},
        json={
            "contents": [{"role": "user", "parts": [
                {"inlineData": {"mimeType": mime, "data": base64.b64encode(data).decode()}}]}],
            "generationConfig": {"audioTranscriptionConfig": config},
        },
        timeout=httpx.Timeout(300.0, connect=20.0),
    )
    if resp.status_code != 200:
        raise TranscriptionError(f"Gemini: {gemini_error(resp)}")
    return parse_gemini(resp.json())


def parse_whisper(resp: dict) -> dict:
    # Whisper invents words over silence; it flags those segments itself.
    ghosts = [(s["start"], s["end"]) for s in resp.get("segments") or []
              if (s.get("no_speech_prob") or 0) > 0.6 and (s.get("avg_logprob") or 0) < -1.0]
    raw = [w for w in resp.get("words") or []
           if not any(a <= (w["start"] + w["end"]) / 2 <= b for a, b in ghosts)]
    return {"words": clean_words(raw), "language": resp.get("language") or ""}


def transcribe_groq(audio: tuple, language: str, vocabulary: list) -> dict:
    from services.groq_client import get_groq_client
    data, _, name = audio
    kwargs = {}
    if language in ("tamil", "tanglish"):
        prompt = WHISPER_TAMIL_PROMPT
        if vocabulary:
            prompt += " " + ", ".join(vocabulary)
        kwargs = {"language": "ta", "prompt": prompt[:800]}
    elif language in LANGUAGE_CODES:
        kwargs = {"language": LANGUAGE_CODES[language][0][:2]}
        if vocabulary:
            kwargs["prompt"] = ", ".join(vocabulary)[:800]
    resp = get_groq_client(timeout=180.0).audio.transcriptions.create(
        file=(name, data), model="whisper-large-v3", response_format="verbose_json",
        timestamp_granularities=["word", "segment"], temperature=0.0, **kwargs,
    )
    return parse_whisper(resp.model_dump())


def transcribe(wav_path: str, spoken_language: str = "", vocabulary: list = None, engine: str = "auto") -> dict:
    """{"words": [...], "language": str, "engine": "gemini" | "groq", "notices": [str]}"""
    vocabulary = [v.strip() for v in vocabulary or [] if v.strip()]
    engines = []
    if get_gemini_api_key() and engine in ("auto", "gemini"):
        engines.append(("gemini", transcribe_gemini))
    if get_groq_api_key() and engine in ("auto", "groq"):
        engines.append(("groq", transcribe_groq))
    if not engines:
        raise TranscriptionError("No speech API key found. Add GEMINI_API_KEY (recommended) or GROQ_API_KEY to your .env file.")

    audio = compress_for_upload(wav_path)
    notices, empty = [], None
    for name, fn in engines:
        try:
            out = fn(audio, spoken_key(spoken_language), vocabulary)
        except Exception as exc:
            notices.append(f"{name} transcription failed ({exc})")
            print("STT notice —", notices[-1])
            continue
        result = {**out, "engine": name, "notices": notices}
        if out["words"]:
            return result
        empty = result
    if empty:
        return empty
    raise TranscriptionError(" | ".join(notices))
