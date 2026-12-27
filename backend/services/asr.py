"""
REELIX — verbatim speech recognition with real word timestamps

Engines, best first for Tamil / Tanglish:
  1. Sarvam saaras:v4      (SARVAM_API_KEY)  verbatim mode keeps fillers and stammers
  2. Gemini Transcribe 1   (GEMINI_API_KEY)  free tier, verbatim + word timestamps
  3. Groq Whisper large-v3 (GROQ_API_KEY)    free tier; tends to tidy stammers away

Every engine returns {"engine", "language", "words": [{"text", "start", "end"}]} in seconds
from the start of the audio. A failing engine falls through to the next one.
"""

import base64
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import wave

import httpx
import numpy as np

from services import stop, usage
from services.audio import get_ffmpeg_bin
from services.keys import gemini_keys, get_key
from services.spoken_specs import write_specs

SARVAM_URL = os.getenv("SARVAM_BASE_URL", "https://api.sarvam.ai")
GEMINI_URL = os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com")
GROQ_URL = os.getenv("GROQ_BASE_URL_REELIX", "https://api.groq.com/openai/v1")

SARVAM_MAX_SECONDS = 28.0  # the REST endpoint rejects clips over 30 s
LANG_CODES = {
    "tamil": "ta", "tanglish": "ta", "english": "en", "hindi": "hi", "malayalam": "ml", "telugu": "te",
    "kannada": "kn", "bengali": "bn", "arabic": "ar", "french": "fr", "spanish": "es", "german": "de",
    "japanese": "ja", "chinese": "zh",
}
SARVAM_LANGS = {"ta", "en", "hi", "ml", "te", "kn", "bn"}


class SpeechError(RuntimeError):
    limit = None  # requests a day, when a service says that they are used up


def lang_code(name: str):
    """'Tamil' / 'Tanglish' → 'ta'; anything unknown (Auto Detect) → None."""
    return LANG_CODES.get((name or "").strip().lower())


def post_with_retry(url, *, attempts=4, timeout=180.0, **kw) -> dict:
    """POST that waits out rate limits / overloads and turns failures into readable errors."""
    for i in range(attempts):
        try:
            res = stop.call(httpx.post, url, timeout=httpx.Timeout(timeout, connect=20.0), **kw)
        except httpx.TransportError as e:
            if i == attempts - 1 or isinstance(e, httpx.ReadTimeout):  # a stuck model stays stuck: move on
                raise SpeechError(f"network error: {e}") from e
            stop.sleep(1.5 * (i + 1))
            continue
        if res.status_code == 200:
            return res.json()
        if res.status_code in (429, 500, 502, 503, 504) and i < attempts - 1:
            try:
                wait = float(res.headers.get("retry-after", ""))
            except ValueError:
                wait = 2.0 * (2 ** i)
            if wait <= 30:
                stop.sleep(wait)
                continue
        try:
            err = res.json().get("error", {})
            msg = err.get("message") if isinstance(err, dict) else str(err)
        except Exception:
            msg = res.text[:200]
        if "free tier is not available" in str(msg):
            raise SpeechError("Google has switched off the free tier for this API key's project. See aistudio.google.com, or use another key")
        hint = {401: "check the API key", 402: "credits are used up", 403: "check the API key",
                429: "free-tier limit reached"}.get(res.status_code)
        if res.status_code == 429 and "perday" in res.text.replace(" ", "").lower():
            hint = "free-tier limit per day reached"
        failure = SpeechError(f"HTTP {res.status_code}{f' ({hint})' if hint else ''}: {msg}")
        named = re.search(r'"quotaValue":\s*"?(\d+)', res.text) or re.search(r"limit: (\d+)", str(msg))
        failure.limit = int(named[1]) if named and hint and "per day" in hint else None
        raise failure
    raise SpeechError("no response")


# ───────────────────────────── several Gemini keys, used in turn ─────────────────────────────

_key_rest = {}   # (key, model or "*" for every model) → time.monotonic() until which it is skipped
_key_turn = {}   # model → which key goes first next time
_key_lock = threading.Lock()


def _key_wait(key, model):
    """Seconds until this key may be used for this model again; 0 when it is ready."""
    return max(0.0, max(_key_rest.get((key, model), 0), _key_rest.get((key, "*"), 0)) - time.monotonic())


def gemini_ready(model) -> bool:
    """True while at least one key can still be used for this model, now or within a minute or so."""
    return any(_key_wait(k, model) <= 90 for k in gemini_keys())


def gemini_post(path, model, *, attempts=1, **kw) -> dict:
    """
    Asks Google with the next key in turn. A key that is refused or has used up its free limit is put aside and the
    next key takes over at once. Trouble with the model itself (overloaded, stuck) is not the key's fault: it is raised.
    """
    keys = gemini_keys()
    with _key_lock:
        turn = _key_turn[model] = _key_turn.get(model, -1) + 1
    order = [keys[(turn + i) % len(keys)] for i in range(len(keys))]
    order = [k for k in order if not _key_wait(k, model)] or sorted((k for k in order if _key_wait(k, model) <= 90), key=lambda k: _key_wait(k, model))
    failure = SpeechError("no Gemini key can be used right now: free limit reached or key refused")
    for i, key in enumerate(order):
        try:
            out = post_with_retry(f"{GEMINI_URL}{path}", attempts=attempts if i == len(order) - 1 else 1,
                                  headers={"x-goog-api-key": key}, **kw)
            usage.answered(model, key)
            return out
        except SpeechError as e:
            text, failure = str(e), e
            if "switched off the free tier" in text or re.search(r"HTTP 40[13]|API key (not valid|expired)", text):
                _key_rest[key, "*"] = time.monotonic() + 1800
            elif "HTTP 429" in text:
                _key_rest[key, model] = time.monotonic() + (3 * 3600 if "per day" in text else 60)
                if "per day" in text:
                    usage.full(model, key, e.limit)
            else:
                raise
            print(f"[gemini] key {keys.index(key) + 1} of {len(keys)} put aside for {model}: {text[:120]}")
    raise failure


# ───────────────────────────── audio helpers ─────────────────────────────

def read_wav(path):
    """16-bit mono WAV → (float32 samples in −1…1, sample rate)."""
    with wave.open(path, "rb") as w:
        rate = w.getframerate()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0, rate


def wav_bytes(samples, rate) -> bytes:
    import io
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())
    return buf.getvalue()


def compressed(wav_path):
    """(bytes, mime) small enough to send inline: FLAC, or MP3 when the recording is long."""
    for args, mime in ((["-c:a", "flac", "-f", "flac"], "audio/flac"),
                       (["-c:a", "libmp3lame", "-b:a", "48k", "-f", "mp3"], "audio/mp3")):
        p = subprocess.run([get_ffmpeg_bin(), "-v", "error", "-i", wav_path, *args, "-"], capture_output=True)
        if p.returncode == 0 and len(p.stdout) < 14_000_000:
            return p.stdout, mime
    raise SpeechError("recording is too long for a single pass (over ~40 minutes)")


def split_points(samples, rate, max_seconds=SARVAM_MAX_SECONDS):
    """Chunk boundaries (in samples), each placed at the quietest moment so no word is split."""
    hop = int(rate * 0.02)
    n = len(samples) // hop
    rms = np.sqrt(np.mean(samples[: n * hop].reshape(n, hop) ** 2, axis=1)) if n else np.zeros(0)
    # 200 ms average: prefer the middle of a real pause over a single quiet hop.
    smooth = np.convolve(rms, np.ones(10) / 10, mode="same") if n else rms
    points, pos = [0], 0
    while len(samples) - pos > max_seconds * rate:
        lo, hi = int((pos + max_seconds * 0.6 * rate) / hop), int((pos + max_seconds * rate) / hop)
        cut = (lo + int(np.argmin(smooth[lo:hi]))) * hop
        points.append(cut)
        pos = cut
    points.append(len(samples))
    return points


# ───────────────────────────── engines ─────────────────────────────

def _sarvam(wav_path, code, keyterms):
    key = get_key("SARVAM_API_KEY")
    samples, rate = read_wav(wav_path)
    points = split_points(samples, rate)
    language = f"{code}-IN" if code in SARVAM_LANGS else "unknown"

    def run(span):
        a, b = span
        if b - a < rate * 0.1:
            return [], None
        data = {"model": "saaras:v4", "mode": "verbatim", "language_code": language,
                "timestamp_granularity": "word"}
        if keyterms:
            data["keyterms"] = json.dumps(keyterms[:50], ensure_ascii=False)
        out = post_with_retry(f"{SARVAM_URL}/speech-to-text", headers={"api-subscription-key": key},
                              data=data, files={"file": ("audio.wav", wav_bytes(samples[a:b], rate), "audio/wav")})
        off = a / rate
        words = [{"text": w["text"],
                  "start": None if w.get("start") is None else w["start"] + off,
                  "end": None if w.get("end") is None else w["end"] + off} for w in out.get("words") or []]
        return _fill_missing(words, off, b / rate), out.get("language_code")

    with stop.Pool(4) as pool:
        parts = list(pool.map(run, zip(points, points[1:])))
    langs = [lang for ws, lang in parts if ws and lang]
    return write_specs([w for ws, _ in parts for w in ws]), (max(set(langs), key=langs.count)[:2] if langs else code)


def _fill_missing(words, lo, hi):
    """Sarvam may return null times for a word it could not align: spread those across the gap."""
    i = 0
    while i < len(words):
        if words[i]["start"] is not None and words[i]["end"] is not None:
            i += 1
            continue
        j = i
        while j < len(words) and (words[j]["start"] is None or words[j]["end"] is None):
            j += 1
        a = words[i - 1]["end"] if i else lo
        b = words[j]["start"] if j < len(words) else hi
        step = max(0.0, min(b - a, 0.5 * (j - i))) / (j - i)
        for k in range(i, j):
            words[k]["start"], words[k]["end"] = a + step * (k - i), a + step * (k - i + 1)
        i = j
    return words


def _gemini(wav_path, code, keyterms):
    audio, mime = compressed(wav_path)
    cfg = {"mode": {"type": "verbatim", "timestamp_granularities": ["word"]}}
    if code:
        cfg["language_codes"] = [f"{code}-IN" if code in SARVAM_LANGS else code]
    out = gemini_post(
        "/v1beta/interactions", "gemini-transcribe-1", attempts=3, timeout=40.0 + len(read_wav(wav_path)[0]) / 16000 * 0.4,
        json={"model": "gemini-transcribe-1",
              "input": [{"type": "audio", "data": base64.b64encode(audio).decode(), "mime_type": mime}],
              "generation_config": {"transcription_config": cfg}})
    words, langs = [], []
    for step in out.get("steps") or []:
        for content in step.get("content") or []:
            for a in content.get("annotations") or []:
                if a.get("type") == "word_info" and a.get("start_offset") and a.get("end_offset"):
                    words.append({"text": a.get("text", ""), "start": float(a["start_offset"].rstrip("s")),
                                  "end": float(a["end_offset"].rstrip("s"))})
                    if a.get("language_code"):
                        langs.append(a["language_code"][:2])
    return words, (max(set(langs), key=langs.count) if langs else code)


def _groq(wav_path, code, keyterms):
    audio, mime = compressed(wav_path)
    data = {"model": "whisper-large-v3", "response_format": "verbose_json", "temperature": "0",
            "timestamp_granularities[]": ["word"]}
    if code:
        data["language"] = code
    hint = ", ".join(keyterms)[:300]
    if code == "ta":
        # Whisper copies the style of its prompt. Without this it answers in English or in nonsense words; with it,
        # it writes code-mixed Tamil and leaves the "umm" in.
        hint = "Hi friends, namma kadaiku vantheenganna, umm... idhu romba nallaa irukkum, paarunga. " + hint
    if hint:
        data["prompt"] = hint
    out = post_with_retry(f"{GROQ_URL}/audio/transcriptions",
                          headers={"Authorization": f"Bearer {get_key('GROQ_API_KEY')}"}, data=data,
                          files={"file": ("audio." + mime.split("/")[1], audio, mime)})
    words = [{"text": w["word"], "start": float(w["start"]), "end": float(w["end"])} for w in out.get("words") or []]
    for a, b in zip(words, words[1:]):  # "thirty two" in an Indian accent comes back as "THAT 2"
        if a["text"].strip() == "THAT" and re.match(r"\s*\d(?!\d)", b["text"]):
            b["text"], b["start"], a["text"] = "3" + b["text"].strip(), a["start"], ""
        if re.fullmatch(r"\s*M\d\s*", a["text"]) and re.fullmatch(r"\s*mac(s|ks)[.,]?\s*", b["text"], re.I):
            b["text"] = "Max"  # "M1 Max"
    for w in words:
        w["text"] = re.sub(r"^\s*THAT\s*(\d)(?!\d)", r"3\1", w["text"])
    name = (out.get("language") or "").lower()
    return words, LANG_CODES.get(name) or (name[:2] or code)


def fill_gaps(samples, rate, words, spoken_language="Tamil"):
    """
    Listens again to stretches where somebody clearly speaks but the recogniser wrote nothing (Whisper sometimes skips
    ten seconds at once). `words` is the list from fit_words_to_sound(); its `sound` entries mark those places.
    """
    holes = []
    for w in words:
        if not w.get("sound"):
            continue
        if holes and w["start"] - holes[-1][1] < 1.0 and not any(holes[-1][1] <= x["start"] < w["start"] and not x.get("sound") for x in words):
            holes[-1][1] = w["end"]
        else:
            holes.append([w["start"], w["end"]])
    holes = [(max(0.0, a - 0.15), b + 0.15) for a, b in holes if b - a > 1.5][:6]
    code, extra = lang_code(spoken_language), []
    for a, b in holes:
        fd, path = tempfile.mkstemp(suffix=".wav")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(wav_bytes(samples[int(a * rate): int(b * rate)], rate))
            for name, key, fn in ENGINES:
                if not get_key(key):
                    continue
                try:
                    got = fn(path, code, [])[0]
                except (SpeechError, KeyError, ValueError) as e:
                    print(f"[fill gaps] {name}: {str(e)[:120]}")
                    continue
                if got:
                    extra += [{"text": w["text"], "start": w["start"] + a, "end": min(w["end"] + a, b)} for w in got if (w["text"] or "").strip()]
                    break
        finally:
            os.remove(path)
    if not extra:
        return None
    return _clean([w for w in words if not w.get("sound")] + extra)


def listen_in_pieces(samples, rate, spans, spoken_language="Tamil", engine=None):
    """
    Second listen, for the mistakes a recogniser hides. Hearing "video unak- ungalukku" it writes "video ungalukku",
    because the next word tells it what was meant. So every stretch between two pauses is heard WITHOUT its
    continuation: all stretches go into one recording in shuffled order (evens, then odds), costing one request.
    Returns the words per span, in the original time.
    """
    order = list(range(0, len(spans), 2)) + list(range(1, len(spans), 2))
    gap, parts, placed, t = np.zeros(int(0.9 * rate), np.float32), [], [], 0.0
    for c in order:
        start = max(0.0, spans[c][0] - 0.05)
        piece = samples[int(start * rate): int((spans[c][1] + 0.08) * rate)].astype(np.float32).copy()
        n = min(int(0.01 * rate), len(piece) // 2)
        if n:
            piece[:n] *= np.linspace(0, 1, n)
            piece[-n:] *= np.linspace(1, 0, n)
        placed.append((c, t, start, len(piece) / rate))
        parts += [piece, gap]
        t += (len(piece) + len(gap)) / rate
    fd, path = tempfile.mkstemp(suffix=".wav")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(wav_bytes(np.concatenate(parts), rate))
        engine = engine or (_sarvam if get_key("SARVAM_API_KEY") else _gemini)
        words = engine(path, lang_code(spoken_language), [])[0]
    finally:
        os.remove(path)
    heard = [[] for _ in spans]
    for w in words:
        # Go by where the word starts: engines stretch the last word of a stretch far into the silence after it.
        t0 = w["start"] + min(0.08, (w["end"] - w["start"]) / 2)
        c, at, start, length = min(placed, key=lambda p: max(p[1] - t0, t0 - p[1] - p[3], 0))
        if at - 0.15 <= t0 <= at + length + 0.05:  # a word that starts in a gap belongs to nobody
            heard[c].append({"text": w["text"], "start": round(w["start"] - at + start, 3),
                             "end": round(min(w["end"], at + length) - at + start, 3)})
    return heard


ENGINES = [("sarvam", "SARVAM_API_KEY", _sarvam), ("gemini", "GEMINI_API_KEY", _gemini), ("groq", "GROQ_API_KEY", _groq)]


def transcribe(wav_path, spoken_language="Auto Detect", keyterms=None) -> dict:
    code = lang_code(spoken_language)
    errors, heard_nothing = [], False
    for name, key, fn in ENGINES:
        if not (gemini_keys() if name == "gemini" else get_key(key)) or (name == "sarvam" and code and code not in SARVAM_LANGS):
            continue
        try:
            raw, language = fn(wav_path, code, keyterms or [])
        except (SpeechError, KeyError, ValueError) as e:
            errors.append(f"{name}: {e}")
            print(f"[asr] {errors[-1]}")
            continue
        words = _clean(raw)
        if words:
            return {"engine": name, "language": language or "", "words": words, "notes": errors}
        heard_nothing = True
    if heard_nothing:
        raise SpeechError("No speech was detected in this video.")
    if errors:
        raise SpeechError("Speech recognition failed — " + " | ".join(errors))
    raise SpeechError("No speech API key found. Add SARVAM_API_KEY (best for Tamil), GEMINI_API_KEY or GROQ_API_KEY to the .env file.")


def _clean(raw):
    """Sorted, non-overlapping, non-empty words."""
    words = []
    for w in sorted((w for w in raw if (w["text"] or "").strip()), key=lambda w: w["start"]):
        start, end = max(0.0, w["start"]), w["end"]
        if words and start < words[-1]["end"]:
            mid = max(words[-1]["start"] + 0.02, (start + words[-1]["end"]) / 2)
            words[-1]["end"] = start = mid
        words.append({"text": w["text"].strip(), "start": round(start, 3), "end": round(max(end, start + 0.04), 3)})
    return words
