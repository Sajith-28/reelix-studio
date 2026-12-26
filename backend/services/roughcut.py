"""
REELIX — automatic rough cut

Finds what an editor removes on the first pass and returns it as a cut list the
user can review and toggle:

  silence   the audio stays below the speech threshold for N frames or more
  stutter   broken words ("vi- video") and accidental doubles ("naan naan")
  retake    a phrase said again; the last, complete take is kept
  filler    um / uh / ம்ம்
  noise     sound the transcript has no word for (often a swallowed stammer);
            suggested only, never cut automatically
"""

import re
import wave
from difflib import SequenceMatcher

import numpy as np

from services.tamil import clean_token, dictionary, romanize

HOP = 0.005  # seconds per loudness sample; 5 frames at 60 fps is only 83 ms

DEFAULTS = {
    "min_silence_frames": 5,   # this many silent frames in a row get trimmed
    "pad_frames": 1,           # silence left on each side so consonants are not clipped
    "sensitivity_db": 0.0,     # + cuts more (louder sounds count as silence), − cuts less
    "cut_silence": True,
    "cut_stutters": True,
    "cut_retakes": True,
    "cut_fillers": True,
}

FILLERS = {"um", "umm", "uh", "uhh", "uhm", "hmm", "hm", "mm", "mmm", "mhm", "er", "erm", "ah", "ahh", "eh",
           "அ", "ம்", "ம்ம்", "ம்ம்ம்", "உம்", "ஹ்ம்", "ஹ்ம்ம்", "ஹ்ம்", "அம்"}
# Doubling these is grammar or emphasis, not a stammer.
REDUPLICATION = {"சின்ன", "வேற", "மெல்ல", "ரொம்ப", "பெரிய", "நல்ல", "தனி", "அப்ப", "வேக", "சீக்கிரம்", "திரும்ப",
                 "போக", "பாத்து", "கொஞ்சம்", "சும்மா", "அடிக்கடி", "ஆமா", "இல்ல", "சரி", "வா", "போ", "இரு",
                 "very", "so", "really", "no", "yes", "bye", "ok", "okay", "more", "much", "many", "hello", "wait", "go",
                 "chinna", "vera", "mella", "romba", "periya", "nalla", "thani", "konjam", "summa", "aama", "illa", "sari"}
SHORT_REAL_WORDS = {"a", "i", "in", "on", "an", "the", "to", "is", "it", "so", "no", "we", "he", "be", "me", "my",
                    "do", "go", "at", "or", "of", "if", "up", "us", "as", "for", "and", "you", "one", "can", "not",
                    "any", "some", "every", "with", "out", "over", "under", "in", "en", "un", "oru"}


# ───────────────────────────── Loudness & silence ─────────────────────────────

def load_wav(path: str) -> tuple:
    """(mono float samples −1…1, sample rate) of a 16-bit WAV."""
    with wave.open(path, "rb") as wf:
        rate, channels = wf.getframerate(), wf.getnchannels()
        data = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return (data.reshape(-1, channels).mean(axis=1) if channels > 1 else data), rate


def loudness(samples, rate: int):
    """RMS level in dB every HOP seconds, over a 20 ms window."""
    hop, win = max(1, int(rate * HOP)), max(1, int(rate * 0.02))
    n = max(1, len(samples) // hop)
    power = np.concatenate([[0.0], np.cumsum(samples.astype(np.float64) ** 2)])
    centre = np.arange(n) * hop + hop // 2
    lo, hi = np.clip(centre - win // 2, 0, len(samples)), np.clip(centre + win // 2, 0, len(samples))
    mean = (power[hi] - power[lo]) / np.maximum(1, hi - lo)
    return 10 * np.log10(np.maximum(mean, 1e-9))  # floor −90 dB


def speech_threshold(db, sensitivity_db: float = 0.0) -> tuple:
    """
    (threshold dB, reliable). Set from this clip's own noise floor and speech
    level, so a fan or a quiet mic does not need manual tuning. Unreliable means
    speech barely rises above the background (music bed): word gaps decide then.
    """
    floor, speech = np.percentile(db, 5), np.percentile(db, 90)
    spread = speech - floor
    # Never closer than 16 dB to the speech level: soft syllables live there.
    thr = min(floor + max(4.0, 0.35 * spread), speech - 16.0) + sensitivity_db
    return float(thr), bool(spread >= 14.0)


def _runs(mask) -> list:
    edges = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(np.int8), [0]])))
    return list(zip(edges[::2], edges[1::2]))


def find_silences(db, words: list, duration: float, fps: float, opts: dict) -> list:
    """[(start, end)] of the silence to remove, padding already taken off."""
    min_len = opts["min_silence_frames"] / fps
    pad = opts["pad_frames"] / fps
    thr, reliable = speech_threshold(db, opts["sensitivity_db"])

    if reliable:
        spans = [(a * HOP, min(duration, b * HOP)) for a, b in _runs(db < thr)]
    else:
        # Speech over music: only gaps between words are safe, with extra room for loose timestamps.
        pad = max(pad, 0.08)
        edges = [0.0] + [t for w in words for t in (w["start"], w["end"])] + [duration]
        spans = [(edges[i], edges[i + 1]) for i in range(0, len(edges), 2)] if words else []

    out = []
    for a, b in spans:
        if b - a < min_len - 1e-6:
            continue
        # The closure of a doubled Tamil stop (paTTu, eTTu) is real silence inside a word.
        if b - a < 0.3 and any(w["start"] + 0.04 < a and b < w["end"] - 0.04 for w in words):
            continue
        a = a if a <= 0.001 else a + pad
        b = b if b >= duration - 0.01 else b - pad
        if b - a >= 1.0 / fps:
            out.append((a, b))
    return out


def quietest(db, lo: float, hi: float, fallback: float) -> float:
    """Time of the lowest level in [lo, hi] — the least audible place to cut."""
    i, j = max(0, int(lo / HOP)), min(len(db), int(hi / HOP) + 1)
    return (i + int(np.argmin(db[i:j]))) * HOP if j > i else fallback


# ───────────────────────────── Speech mistakes ─────────────────────────────

def _is_fragment(word: str, nxt: str) -> str:
    """'' | 'sure' | 'maybe' — is `word` a broken start of `nxt`?"""
    marked = word.rstrip(".,… ").endswith(("-", "–", "—"))
    a, b = clean_token(word).rstrip("்"), clean_token(nxt)
    if not a or not b or not b.startswith(a) or len(a) >= len(b):
        return "sure" if marked and a and b.startswith(a[:1]) else ""
    if marked:
        return "sure"
    if len(a) > 0.6 * len(b):
        return ""  # "video videos", "naan naanum": two real words
    return "maybe" if a in SHORT_REAL_WORDS or clean_token(word) in dictionary() else "sure"


def _phrase(words: list) -> str:
    return " ".join(clean_token(w["word"]) for w in words)


def find_mistakes(words: list) -> list:
    """[{"first", "last", "kind", "sure", "reason"}] — word index ranges to remove (inclusive)."""
    found, i, n = [], 0, len(words)
    toks = [clean_token(w["word"]) for w in words]

    def add(first, last, kind, sure, reason):
        found.append({"first": first, "last": last, "kind": kind, "sure": sure, "reason": reason})

    while i < n:
        # A repeated phrase: longest match first, allowing up to two stray words between the takes.
        hit = None
        for size in range(min(12, (n - i) // 2), 1, -1):
            for gap in range(0, 3):
                j = i + size + gap
                if j + size > n:
                    break
                a, b = " ".join(toks[i:i + size]), " ".join(toks[j:j + size])
                if a == b or (size >= 3 and SequenceMatcher(None, a, b).ratio() >= 0.9):
                    # "vera level vera level" said fluently can be emphasis: ask, do not cut.
                    hit = (j, size >= 3 or words[j]["start"] - words[j - 1]["end"] > 0.12)
                    break
            if hit:
                break
        if hit and len(set(toks[i:hit[0]])) > 1:
            add(i, hit[0] - 1, "retake", hit[1], f'Said again: "{" ".join(w["word"] for w in words[i:hit[0]])}"')
            i = hit[0]
            continue

        word = words[i]
        if toks[i] in FILLERS or romanize(toks[i]) in FILLERS:
            # "அ அது" is a stammer of the next word; either way it goes.
            add(i, i, "filler", True, f'Filler "{word["word"]}"')
        elif i + 1 < n:
            nxt = words[i + 1]
            gap = nxt["start"] - word["end"]
            fragment = _is_fragment(word["word"], nxt["word"]) if gap < 1.2 else ""
            if toks[i] and toks[i] == toks[i + 1] and gap < 1.2:
                fluent = gap < 0.08 and len(toks[i]) >= 3
                add(i, i, "stutter", toks[i] not in REDUPLICATION and not fluent, f'Repeated "{word["word"]}"')
            elif fragment:
                add(i, i, "stutter", fragment == "sure", f'Broken word "{word["word"]}" → "{nxt["word"]}"')
        i += 1
    return found


RETAKE_SYSTEM = """You are a video editor doing a rough cut of a talking-head reel. The speaker mixes Tamil and English.
You get the verbatim transcript as numbered words, with long pauses marked. Find only delivery mistakes:
- false_start: a sentence begun, abandoned, then restarted (keep the last complete version)
- retake: the same sentence said again, perhaps worded slightly differently (keep the last complete version)
- broken: a word broken off or misspoken and then corrected
Do not remove content, emphasis, jokes, or natural repetition. If unsure, leave it out.
Reply with JSON: {"remove":[{"from":<first word number>,"to":<last word number>,"type":"false_start|retake|broken","reason":"<max 8 words, English>"}]}"""


def llm_mistakes(words: list, complete) -> list:
    """Reworded retakes that string matching cannot see. `complete(system, user)` returns a dict."""
    out = []
    size, overlap = 350, 40
    for base in range(0, max(1, len(words) - overlap), size - overlap):
        chunk, parts = words[base:base + size], []
        for k, w in enumerate(chunk):
            if k and w["start"] - chunk[k - 1]["end"] > 0.6:
                parts.append(f"(pause {w['start'] - chunk[k - 1]['end']:.1f}s)")
            parts.append(f"{base + k}:{w['word']}")
        for item in complete(RETAKE_SYSTEM, " ".join(parts)).get("remove") or []:
            try:
                first, last = int(item["from"]), int(item["to"])
            except (KeyError, TypeError, ValueError):
                continue
            if not (base <= first <= last < base + len(chunk)) or last >= len(words) - 1:
                continue
            removed = _phrase(words[first:last + 1])
            after = _phrase(words[last + 1:last + 1 + (last - first + 1) + 3])
            # Auto-cut only when what follows really resembles what is removed.
            alike = SequenceMatcher(None, removed, after).find_longest_match().size / max(1, len(removed))
            sure = last - first < 30 and (alike >= 0.4 or (item.get("type") == "broken" and last - first <= 1))
            out.append({"first": first, "last": last, "kind": "stutter" if item.get("type") == "broken" else "retake",
                        "sure": sure, "reason": str(item.get("reason") or "Abandoned take")[:80]})
    return out


# ───────────────────────────── The cut list ─────────────────────────────

def _drop_covered(items: list) -> list:
    """Removes findings that sit inside a larger one of at least equal confidence."""
    out = []
    for m in sorted(items, key=lambda m: (not m["sure"], -(m["last"] - m["first"]))):
        if not any(k["first"] <= m["first"] and m["last"] <= k["last"] for k in out):
            out.append(m)
    return sorted(out, key=lambda m: m["first"])


def build_cuts(db, words: list, duration: float, fps: float, mistakes: list, options: dict = None) -> list:
    """The reviewable cut list, sorted by time. Cuts that are only suggestions have enabled=False."""
    opts = {**DEFAULTS, **{k: v for k, v in (options or {}).items() if k in DEFAULTS and v is not None}}
    opts["min_silence_frames"] = max(2, int(opts["min_silence_frames"]))
    opts["pad_frames"] = max(0, min(int(opts["pad_frames"]), (opts["min_silence_frames"] - 1) // 2))
    on = {"stutter": opts["cut_stutters"], "retake": opts["cut_retakes"], "filler": opts["cut_fillers"]}
    cuts = []

    for a, b in find_silences(db, words, duration, fps, opts):
        cuts.append({"start": a, "end": b, "kind": "silence", "enabled": bool(opts["cut_silence"]),
                     "reason": f"{round((b - a) * fps)} silent frames", "text": ""})

    for m in _drop_covered(mistakes):
        first, last = words[m["first"]], words[m["last"]]
        prev_end = words[m["first"] - 1]["end"] if m["first"] else 0.0
        next_start = words[m["last"] + 1]["start"] if m["last"] + 1 < len(words) else duration
        start = quietest(db, max(prev_end - 0.02, first["start"] - 0.12), first["start"] + 0.02, first["start"])
        end = quietest(db, max(start, last["end"] - 0.02), max(last["end"], next_start) + 0.01, next_start)
        if end - start >= 1.0 / fps:
            cuts.append({"start": start, "end": end, "kind": m["kind"], "enabled": bool(m["sure"] and on[m["kind"]]),
                         "reason": m["reason"],
                         "text": " ".join(w["word"] for w in words[m["first"]:m["last"] + 1])})

    # Clear sound with no word attached: Whisper swallows stammers, this puts them back on the table.
    thr, reliable = speech_threshold(db, opts["sensitivity_db"])
    if reliable and words:
        for a, b in _runs(db > thr + 6):
            s, e = a * HOP, b * HOP
            if e - s >= 0.15 and not any(w["start"] < e + 0.03 and w["end"] > s - 0.03 for w in words):
                cuts.append({"start": s, "end": e, "kind": "noise", "enabled": False,
                             "reason": "Sound without words: stammer, breath or noise", "text": ""})

    cuts.sort(key=lambda c: (c["start"], c["end"]))
    return [{**c, "id": i, "start": round(c["start"], 3), "end": round(c["end"], 3)} for i, c in enumerate(cuts, 1)]


def waveform(db, bars: int = 600) -> list:
    """0–100 heights for the timeline."""
    bars = min(bars, len(db))
    # Equal time per bar (array_split would make the first bars longer and drift).
    edges = np.linspace(0, len(db), bars + 1).astype(int)
    peaks = np.maximum.reduceat(db, edges[:-1])
    top = max(float(peaks.max()), -50.0)
    return [int(v) for v in np.clip((peaks - (top - 45)) / 45 * 100, 3, 100)]
