"""
REELIX — rough-cut engine

Works on verbatim words + the audio itself and produces a list of proposed cuts:

  silence   the level drops to room tone for >= N video frames (default 5)
  filler    umm / uh / அ... 
  stammer   broken or repeated word — the clean take that follows is kept
  retake    a phrase started again — the last, complete take is kept
  blooper   "sorry", a sentence given up and re-said after a pause, cues to the crew ("next", "once more")
  noise     breath / click stranded between two silences
  manual    words the editor struck out in the transcript

Nothing is destroyed: every cut can be switched off and the keep-list is recomputed.
All final boundaries are whole video frames.
"""

import math
import re
from difflib import SequenceMatcher

import numpy as np

from services.tanglish import romanize

HOP = 0.01  # seconds per loudness value
AUTO_CONFIDENCE = 0.75
MIN_CLIP_FRAMES = 3

DEFAULTS = {
    "silence": True,
    "min_silence_frames": 5,  # a pause this long (or longer) is trimmed
    "pad_frames": 1,          # frames of air left on each side of a trimmed pause
    "fillers": True,
    "mistakes": True,
}

_EDGE = re.compile(r"^[^\w\u0B80-\u0BFF]+|[^\w\u0B80-\u0BFF]+$")
_FILLER = re.compile(r"^(u+h*m+|u+h+m*|a+h+|h+m+|m{2,}|e+r+m*|[அஆஎஏஉ]+|[அஉ]ம்+|(ம்){2,}|ம்+|ஹ்?ம்+|ஹு?ம்+)$")
# Tamil and spoken English double these on purpose ("chinna chinna", "very very").
_REDUPLICATED = {
    "சின்ன", "பெரிய", "வேற", "நல்ல", "சும்மா", "மெதுவா", "தனி", "ஒவ்வொரு", "வேகமா", "சீக்கிரம்", "சரி", "ஆமா", "இல்ல",
    "இல்லை", "வா", "போ", "வாங்க", "போங்க", "அப்படியே", "கொஞ்சம்", "அடிக்கடி", "பாத்து", "ஒரு", "oru", "திரும்ப", "நிறைய",
    "thank", "you", "thanks", "thankyou", "நன்றி", "தேங்க்ஸ்", "தேங்க்யூ", "தேங்க்", "யூ", "nandri",
    "very", "really", "so", "bye", "no", "yes", "ok", "okay", "more", "again", "never", "go", "wow", "ha",
    "chinna", "periya", "vera", "nalla", "summa", "seri", "aama", "illa", "vaanga", "ponga", "konjam",
}
_SHORT_WORDS = set("a i in an on so to we he me be no do is it as at or of the my if by up us am go oh ok and for "
                   "any can was who how now not one our out all are but her his has had she you".split())


# What people say when a take goes wrong, and what they say to the crew or to themselves between takes.
_SORRY = {"sorry", "sorri", "saari", "sari-sorry", "சாரி", "ஸாரி", "சொரி", "சாரிங்க", "oops", "ayyo", "ஐயோ", "அய்யோ", "retake", "ரீடேக்",
          "ரிடேக்", "ரீட்டேக்"}
_RETAKE_PHRASES = [p.split() for p in (
    "once more", "one more", "one more time", "one more take", "ஒன்ஸ் மோர்", "ஒன் மோர்", "ஒன் மோர் டைம்", "ஒன் மோர் டேக்", "take again",
    "again edukalaam", "திரும்ப எடுக்கலாம்", "மறுபடியும் எடுக்கலாம்", "இன்னொரு தடவ", "இன்னொரு தடவை", "innoru thadava", "let me start again")]
_CUES = {"so", "சோ", "and", "அண்ட்", "but", "பட்", "ok", "okay", "ஓகே", "சரி", "seri", "next", "நெக்ஸ்ட்", "அடுத்தது", "அடுத்து", "aduthadhu",
         "aduthathu", "ready", "ரெடி", "action", "ஆக்ஷன்", "ஆக்‌ஷன்", "rolling", "ரோலிங்", "start", "ஸ்டார்ட்", "wait", "வெயிட்", "one", "two", "three",
         "அப்ப", "அப்போ", "appo", "appa", "ஆனா", "aana", "again", "அகெய்ன்", "போலாமா", "polama", "போலாம்", "polaam", "மறுபடியும்", "திரும்ப"}
_OPENERS = {"so", "சோ", "and", "அண்ட்", "but", "பட்", "ok", "okay", "ஓகே", "சரி", "seri", "அப்ப", "அப்போ", "appo", "appa", "ஆனா", "aana"}
# "unga neenga", "en naan": a possessive straight before a subject pronoun is a slip corrected on the spot.
_POSSESSIVE = {"உங்க", "unga", "என்", "en", "எங்க", "enga", "நம்ம", "namma", "உன்", "un"}
_DATIVE = {("உனக்கு", "உங்களுக்கு"), ("unakku", "ungalukku"), ("எனக்கு", "எங்களுக்கு"), ("enakku", "engalukku"), ("உன்ன", "உங்கள"), ("உன்னோட", "உங்களோட")}
_SUBJECT = {"நீங்க", "neenga", "நான்", "naan", "நாங்க", "naanga", "நாம", "naama"}  # not நீ: it is also how "knee" is written


def norm(text):
    return _EDGE.sub("", (text or "").lower())


def settings_with_defaults(settings=None):
    out = dict(DEFAULTS)
    for k, v in (settings or {}).items():
        if k in out and v is not None:
            out[k] = bool(v) if isinstance(DEFAULTS[k], bool) else int(v)
    out["min_silence_frames"] = max(2, min(120, out["min_silence_frames"]))
    out["pad_frames"] = max(0, min(15, out["pad_frames"]))
    return out


# ───────────────────────────── silence ─────────────────────────────

def loudness(samples, rate):
    """dBFS every 10 ms (20 ms window)."""
    hop, win = int(rate * HOP), int(rate * HOP * 2)
    n = max(1, int(math.ceil(len(samples) / hop)))
    padded = np.pad(samples.astype(np.float64), (win // 4, win + hop))
    csum = np.concatenate([[0.0], np.cumsum(padded ** 2)])
    idx = np.arange(n) * hop
    rms = np.sqrt(np.maximum(0, csum[idx + win] - csum[idx]) / win)
    return np.maximum(-90.0, 20 * np.log10(np.maximum(rms, 1e-7)))


def silence_threshold(db):
    """
    Level separating speech from room tone, adapted to this recording.
    None when the two cannot be told apart (music bed, very noisy room).
    """
    speech = np.percentile(db, 90)
    if speech < -60:
        return None
    # Room tone = the lowest level held for 50 ms, so a fast talker with a single pause still works.
    held = np.max(np.lib.stride_tricks.sliding_window_view(db, 5), axis=1) if len(db) >= 5 else db
    real = held[held > -85.0]  # digital silence (encoder padding, muted parts) says nothing about the room
    floor = float(real.min()) if len(real) else -90.0
    if floor > speech - 14.0 and held.min() <= -85.0:
        floor = -90.0
    thr = min(max(floor + 6.0, speech - 30.0), speech - 14.0)
    return float(thr) if thr > floor + 1.0 else None


def _runs(mask):
    edges = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(np.int8), [0]])))
    return list(zip(edges[::2], edges[1::2]))


def find_silences(db, words, fps, duration, cfg):
    """[(start, end)] of every pause lasting at least min_silence_frames, before padding."""
    need = cfg["min_silence_frames"] / fps - 1e-6
    thr = silence_threshold(db)
    if thr is None:
        # Music or heavy noise under the voice: trust the gaps between recognised words.
        if not words:
            return []
        marks = [0.0] + [t for w in words for t in (w["start"], w["end"])] + [duration]
        return [(a, b) for a, b in zip(marks[::2], marks[1::2]) if b - a >= need]

    level = np.full(len(db), thr)
    if words:
        # Between words only breaths and room noise are left, so be a little stricter there.
        speech = np.percentile(db, 90)
        level[:] = min(thr + 6.0, speech - 12.0) if speech - 12.0 > thr else thr
        for w in words:
            level[max(0, int(w["start"] / HOP) - 3): int(w["end"] / HOP) + 4] = thr
    quiet = db < level
    # A click shorter than 30 ms does not end a pause.
    for a, b in _runs(~quiet):
        if b - a < 3 and a > 0 and b < len(quiet):
            quiet[a:b] = True

    out = []
    for a, b in _runs(quiet):
        s, e = float(a * HOP), float(min(b * HOP, duration))
        if e - s < need:
            continue
        # Tamil doubled stops (kk, tt, pp) close the mouth for 100-200 ms inside a word: never cut those.
        inside = any(w["start"] + 0.05 < s and e < w["end"] - 0.05 for w in words)
        if inside and e - s < 0.35:
            continue
        out.append((s, e))
    # Nobody is speaking for a while: handling a phone, moving on the sofa, crew noise. Loud or not, it goes.
    if words:
        marks = [0.0] + [t for w in words for t in (w["start"], w["end"])] + [duration]
        for a, b in zip(marks[::2], marks[1::2]):
            if b - a >= max(need, 0.8):
                out = [(s, e) for s, e in out if e <= a or s >= b] + [(a, b)]
    return sorted(out)


def silence_cuts(db, words, fps, duration, cfg):
    if not cfg["silence"]:
        return []
    pad = cfg["pad_frames"] / fps
    cuts = []
    for s, e in find_silences(db, words, fps, duration, cfg):
        a = 0.0 if s <= HOP else s + pad
        b = duration if e >= duration - HOP * 2 else e - pad
        if b - a >= 1.0 / fps - 1e-6:
            cuts.append({"type": "silence", "start": a, "end": b, "confidence": 1.0,
                         "reason": f"{round((e - s) * fps)} frames of silence"})
    return cuts


def _spoken_length(text):
    """Rough shortest time (s) a word can take: Tamil by syllable letter, other scripts by character."""
    tamil = sum(1 for ch in text if "\u0B85" <= ch <= "\u0BB9")
    return 0.066 * tamil + 0.036 * sum(1 for ch in text if ch.isalnum() and not "\u0B80" <= ch <= "\u0BFF")


def fit_words_to_sound(words, db):
    """
    Speech engines stretch a word across the pause after it, and the free ones leave out "umm" and "ro- ro-"
    altogether. This trims each word to the sound that is really its own and adds every audible leftover as
    a `sound` entry, so it gets reviewed instead of staying hidden in the edit.
    """
    thr = silence_threshold(db)
    if thr is None or not words:
        return words
    voiced = []
    for a, b in _runs(db >= thr):
        if voiced and (a - voiced[-1][1]) * HOP < 0.12:
            voiced[-1][1] = b
        else:
            voiced.append([a, b])
    voiced = [(float(a * HOP), float(b * HOP)) for a, b in voiced if (b - a) * HOP >= 0.04]
    loud = np.percentile(db, 90) - 18.0

    out, spare = [], []
    limits = [w["start"] for w in words[1:]] + [len(db) * HOP]
    spare += [(a, min(b, words[0]["start"])) for a, b in voiced if a < words[0]["start"]]
    for w, limit in zip(words, limits):
        parts = [(max(a, w["start"]), min(b, limit)) for a, b in voiced if b > w["start"] + 0.02 and a < limit - 0.02]
        if not parts or parts[0][0] >= w["end"]:
            out.append(dict(w))
            spare += parts
            continue
        need, k, have = _spoken_length(w["text"]), 1, parts[0][1] - parts[0][0]
        while k < len(parts) and have < need and parts[k][0] - parts[k - 1][1] < 0.3:
            have += parts[k][1] - parts[k][0]
            k += 1
        out.append({**w, "start": round(parts[0][0], 3), "end": round(parts[k - 1][1], 3)})
        spare += parts[k:]
    for i, (a, b) in enumerate(spare):
        nxt = next((w for w in out if w["start"] >= a), None)
        if nxt and nxt["start"] - b < 0.03 and b - a < 0.3:
            nxt["start"] = round(a, 3)  # the engine marked this word a little late
        elif b - a >= 0.08 and db[int(a / HOP): max(int(a / HOP) + 1, int(b / HOP))].max() >= loud:
            out.append({"text": "…", "start": round(a, 3), "end": round(b, 3), "sound": True})
    for w in list(out):  # "unga aa…": a drawn-out hesitation glued to the end of a short word
        at = _hesitation_after(w, db)
        if at:
            out.append({"text": "…", "start": round(at, 3), "end": w["end"], "sound": True})
            w["end"] = round(at, 3)
    return sorted(out, key=lambda w: w["start"])


def _hesitation_after(word, db):
    """
    Where a hesitation starts inside a word, or None. Asks for a lot, because Tamil words have natural dips
    (sutthi, exercise): over three times the length the word needs, a deep dip after a complete word, and a
    steady vowel behind it.
    """
    need, span = _spoken_length(word["text"]), word["end"] - word["start"]
    if word.get("sound") or span < max(0.6, 3.2 * need):
        return None
    d = np.convolve(db, np.ones(3) / 3, "same")[int(word["start"] / HOP): int(word["end"] / HOP)]
    best = None
    for k in range(int(max(need, 0.15) / HOP), len(d) - 25):
        depth = min(d[:k].max(), d[k:].max()) - d[k]
        if d[k] == d[max(0, k - 5): k + 6].min() and depth >= 12 and (best is None or depth > best[1]):
            best = (k, depth)
    if best is None:
        return None
    vowel = d[best[0] + 5: best[0] + 5 + 25]
    return word["start"] + best[0] * HOP if len(vowel) >= 15 and float(np.std(vowel)) < 5 else None


def sound_mistakes(words):
    """Audible leftovers that nobody identified as speech: short ones are cut, long ones only suggested."""
    out = []
    for i, w in enumerate(words):
        if w.get("sound"):
            kind = w.get("kind") or "filler"
            short = w["end"] - w["start"] <= 1.2
            out.append({"type": kind, "i": i, "j": i, "sound": i, "confidence": 0.9 if w.get("kind") else 0.76 if short else 0.5,
                        "reason": {"stammer": "Broken word"}.get(kind, "Hesitation sound") if w.get("kind")
                        else "Sound with no words" if short else "Not transcribed: check this part"})
    return out


# ───────────────────────────── spoken mistakes ─────────────────────────────

def _same(a, b):
    return a == b or (min(len(a), len(b)) >= 4 and SequenceMatcher(None, a, b).ratio() >= 0.8)


def find_mistakes(words):
    """Rule-based detection on word indices: [{type, i, j, confidence, reason}] — i..j inclusive is removed."""
    toks = ["" if w.get("sound") else norm(w.get("say") or w["text"]) for w in words]
    n = len(toks)
    found, taken = [], set()

    def add(kind, i, j, conf, reason, **extra):
        found.append({"type": kind, "i": i, "j": j, "confidence": conf, "reason": reason, **extra})
        taken.update(range(i, j + 1))

    for m in sound_mistakes(words):
        add(m["type"], m["i"], m["j"], m["confidence"], m["reason"], sound=m["i"])
    for i, w in enumerate(words):
        if w.get("half"):
            add("stammer", i, i, 0.92, "Half word, said properly right after", sure=True)
        if i not in taken and (_FILLER.match(toks[i]) or not toks[i]):
            add("filler", i, i, 0.95, "Filler sound")

    live = [i for i in range(n) if i not in taken]  # compare speech as if the fillers were gone

    # Phrases said again: keep the last take. Longest match first.
    for size in range(8, 1, -1):
        p = 0
        while p + size * 2 <= len(live):
            first = live[p:p + size]
            hit = None
            for q in range(p + size, min(p + size + 6, len(live) - size + 1)):
                again = live[q:q + size]
                if words[again[0]]["start"] - words[first[0]]["start"] > 15:
                    break
                same = sum(_same(toks[x], toks[y]) for x, y in zip(first, again))
                if same >= size - (1 if size >= 4 else 0) and _same(toks[first[0]], toks[again[0]]):
                    hit = q
                    break
            if hit is None or any(k in taken for k in live[p:hit]):
                p += 1
                continue
            between = hit - (p + size)
            conf = 0.88 if size >= 3 else 0.8
            exact = all(_same(toks[x], toks[y]) for x, y in zip(first, live[hit:hit + size]))
            closed = bool(re.search(r"[.?!।]$", words[live[hit] - 1]["text"].strip()))  # "...IVF incubator-nu solluvaanga. IVF incubator vandhu"
            if between > 1 or not exact or (between and closed):  # "video panna views varum, video panna money varum" is style, not a mistake
                conf = 0.6
            if all(toks[k] in _REDUPLICATED for k in first):
                conf = 0.45  # "thank you thank you", "vaanga vaanga"
            add("retake", live[p], live[hit] - 1, conf, "Said again — keeping the later take")
            p = hit
    live = [i for i in live if i not in taken]

    for a, b in zip(live, live[1:]):
        x, y = toks[a], toks[b]
        gap = words[b]["start"] - words[a]["end"]
        length = words[a]["end"] - words[a]["start"]
        if a in taken or gap > 2.0:
            continue
        broken = words[a]["text"].rstrip().endswith(("-", "–", "—", "…", "..."))
        if x == y:
            if x.isdigit():
                continue
            add("stammer", a, b - 1, 0.45 if x in _REDUPLICATED else 0.85, "Word repeated")
        elif broken:
            add("stammer", a, b - 1, 0.85, "Word broken off")
        elif y.startswith(x) and len(y) - len(x) >= 2 and x not in _SHORT_WORDS and length < 0.45:
            add("stammer", a, b - 1, 0.8 if len(x) <= 3 else 0.55, "Started the word again")
    for m in found:  # the AI put these words back itself, so it never judged them as a mistake
        m["restored"] = any(w.get("restored") for w in words[m["i"]:m["j"] + 1])
    return found


def speech_chunks(words, gap=0.22):
    """[(first, last)] word ranges spoken without a pause."""
    out = []
    for i, w in enumerate(words):
        if out and w["start"] - words[i - 1]["end"] < gap:
            out[-1][1] = i
        else:
            out.append([i, i])
    return [tuple(c) for c in out]


def _letters(word):
    """The word as its sounds in Latin letters, for comparing how two words begin."""
    return re.sub(r"[^a-z0-9]", "", romanize(norm(word)).lower())


def hidden_half_words(words, spans, heard):
    """
    Compares the second listen with the transcript. A word that only shows up when a stretch is heard on its own,
    right at its end, and that begins like the next word, is a half word: "video unak- | ungalukku".
    `spans` are (first, last) word ranges. Returns [(index of the word hiding it, new word)].
    """
    out = []
    for c, ((a, b), alone) in enumerate(zip(spans, heard)):
        if c + 1 >= len(spans) or not alone or words[b].get("sound") or len(alone) < 2:
            continue
        nxt = words[spans[c + 1][0]]
        extra, last = alone[-1], alone[-2]
        x, y = _letters(extra["text"]), _letters(nxt.get("say") or nxt["text"])
        known = _letters(words[b]["text"])
        if len(x) < 2 or x[:2] != y[:2] or nxt["start"] - words[b]["end"] > 1.2:
            continue
        if x == known or SequenceMatcher(None, x, known).ratio() >= 0.75:
            continue  # that word is already in the transcript
        if SequenceMatcher(None, _letters(last["text"]), known).ratio() < 0.6:
            continue  # the word before it must be the last one we know, or the two listens are not aligned
        start = min(max(extra["start"], words[b]["start"] + 0.08), words[b]["end"] - 0.06)
        out.append((b, {"text": extra["text"], "start": round(start, 3), "end": words[b]["end"], "half": True, "restored": True}))
    return out


def sound_spans(db, gap=0.13):
    """[(start, end)] of every stretch of voice between two audible pauses, read from the sound itself."""
    thr = silence_threshold(db)
    if thr is None:
        return []
    out = []
    for a, b in _runs(db >= thr):
        if out and (a - out[-1][1]) * HOP < gap:
            out[-1][1] = b
        else:
            out.append([a, b])
    return [(float(a * HOP), float(b * HOP)) for a, b in out if (b - a) * HOP >= 0.12]


def half_words_by_sound(words, spans, heard):
    """
    Like hidden_half_words(), for engines whose word times hide the pause (Whisper): the stretches come from
    sound_spans(), and the end of one is compared with the beginning of the next as both were heard on their own.
    """
    def like(a, b, least):
        return SequenceMatcher(None, a, b).ratio() >= least

    out = []
    for c in range(len(spans) - 1):
        alone, after = heard[c], heard[c + 1]
        (s0, e0), (s1, _) = spans[c], spans[c + 1]
        if len(alone) < 2 or s1 - e0 > 1.2:
            continue
        # Nothing came back for the next stretch: the first transcript knows the word that is spoken there.
        known = next((w["text"] for w in words if not w.get("sound") and w["start"] < s1 + 0.15 and w["end"] > s1 + 0.1), "")
        x, y, before = _letters(alone[-1]["text"]), _letters(after[0]["text"] if after else known), _letters(alone[-2]["text"])
        if len(x) < 2 or x[:2] != y[:2] or x == y or len(y) < len(x):
            continue
        near = [i for i, w in enumerate(words) if not w.get("sound") and w["end"] > s0 - 0.05 and w["start"] < s1 + 0.6]
        full = next((i for i in near if like(_letters(words[i]["text"]), y, 0.7) and words[i]["end"] > s1), None)
        if full is None or full == 0 or words[full - 1].get("sound"):
            continue
        host = full - 1
        # The transcript must know the word before and the full word, with nothing in between.
        if not like(_letters(words[host]["text"]), before, 0.6) and not like(_letters(words[host].get("say") or ""), before, 0.6):
            continue
        start = max(alone[-1]["start"], words[host]["start"] + 0.08)
        if not 0.06 <= e0 - start <= 0.7:
            continue
        out.append((host, {"text": alone[-1]["text"], "start": round(start, 3), "end": round(e0, 3), "half": True, "restored": True, "next": round(s1, 3)}))
    return out


def restore_chunk(words, texts, db=None):
    """
    Rewrites one stretch of speech with the words really heard in it. Words that were already right keep
    their exact times; a word the recogniser swallowed takes its share of the neighbour that hid it.
    """
    old = [norm(w.get("say") or w["text"]) for w in words]
    alt = [norm(romanize(w["text"])) for w in words]
    new = [norm(t) for t in texts]
    # Best in-order pairing of the new words with the old ones; later copies win, since a half word comes first.
    n, m = len(new), len(old)
    score = [[0] * (m + 1) for _ in range(n + 1)]
    same = lambda x, y: not words[y].get("sound") and (new[x] == old[y] or _alike(new[x], old[y]) or _alike(new[x], alt[y]))  # noqa: E731
    for x in range(1, n + 1):
        for y in range(1, m + 1):
            score[x][y] = max(score[x - 1][y], score[x][y - 1], score[x - 1][y - 1] + (2 + (new[x - 1] in (old[y - 1], alt[y - 1])) if same(x - 1, y - 1) else 0))
    pair, x, y = {}, n, m
    while x and y:
        if same(x - 1, y - 1) and score[x][y] == score[x - 1][y - 1] + 2 + (new[x - 1] in (old[y - 1], alt[y - 1])):
            pair[x - 1] = y - 1
            x, y = x - 1, y - 1
        elif score[x][y] == score[x][y - 1]:
            y -= 1
        else:
            x -= 1
    thr = silence_threshold(db) if db is not None else None

    def sound_between(a, b):
        """Seconds of actual voice between two moments: a silent gap cannot hold a lost word."""
        if thr is None:
            return b - a
        return float(np.count_nonzero(db[int(a / HOP): int(b / HOP)] >= thr) * HOP)

    out, x = [], 0
    while x < n:
        if x in pair:
            out.append(dict(words[pair[x]]))
            x += 1
            continue
        run = x
        while run < n and run not in pair:
            run += 1
        lost = texts[x:run]
        after = words[pair[run]]["start"] if run < n else words[-1]["end"]
        before = words[pair[x - 1]]["end"] if x else words[0]["start"]
        if sound_between(before, after) < 0.09 * len(lost):  # no free sound left: it is hidden inside the word before (or after)
            if out:
                host = out.pop()
                share, a, b = [host["text"], *lost], host["start"], host["end"]
            else:
                host, a, b = words[pair[run]] if run < n else words[0], words[0]["start"], 0
                b = host["end"]
                share = [*lost, host["text"]]
        else:
            host, share, a, b = None, lost, before, after
        # A half word is clipped short, so it gets less than its letters suggest.
        size = [max(0.05, _spoken_length(p)) * (0.75 if p.endswith("-") else 1.0) for p in share]
        total, t, pieces = sum(size), a, []
        for p, part in zip(share, size):
            d = (b - a) * part / total
            pieces.append({"text": p, "start": round(t, 3), "end": round(t + d, 3), "restored": True})
            t += d
        if host is not None and run < n and not out and x == 0:  # hidden inside the first known word
            out += pieces[:-1] + [{**host, "start": pieces[-1]["start"], "end": pieces[-1]["end"]}]
            x = run + 1
            continue
        if host is not None:
            pieces[0] = {**host, "start": pieces[0]["start"], "end": pieces[0]["end"]}
        out += pieces
        x = run
    return out


def _alike(a, b):
    """Same word allowing for endings: muscles / muscles-la, weak / weak-aa, மசில்ஸ் / மசில்ஸ்ல."""
    if _same(a, b):
        return True
    short, long = sorted((a.replace("-", ""), b.replace("-", "")), key=len)
    return len(short) >= 3 and long.startswith(short.rstrip("்")) and len(long) - len(short) <= 4


def _matches(first, again):
    """Longest common subsequence of alike words."""
    row = [0] * (len(again) + 1)
    for x in first:
        prev = 0
        for k, y in enumerate(again, 1):
            prev, row[k] = row[k], prev + 1 if _alike(x, y) else max(row[k], row[k - 1])
    return row[-1]


def find_bloopers(words):
    """
    Whole takes that went wrong, found from how people behave in front of a camera, so it works offline:
      * a sentence is given up, there is a pause (often "sorry", often a look at the phone), and it starts again
      * "sorry" / "retake" / "once more"
      * a lone cue between two pauses: "so…", "next", "aduthadhu", "ready"
      * a wrong pronoun corrected at once: "unga- neenga"
    Same output as find_mistakes(); `sure` marks evidence strong enough to stand without the AI agreeing.
    """
    n = len(words)
    toks = ["" if w.get("sound") else norm(w.get("say") or w["text"]) for w in words]
    raw = ["" if w.get("sound") else norm(w["text"]) for w in words]
    noise = {i for i in range(n) if not toks[i] or _FILLER.match(toks[i]) or _FILLER.match(raw[i])}
    sorry = {i for i in range(n) if toks[i] in _SORRY or raw[i] in _SORRY}
    for i in range(n):
        for p in _RETAKE_PHRASES:
            if raw[i:i + len(p)] == p or toks[i:i + len(p)] == p:
                sorry.update(range(i, i + len(p)))
    live = [i for i in range(n) if i not in noise and i not in sorry]
    ends = {i for i in range(n) if re.search(r"[.?!।]$", words[i]["text"].strip())}  # sentence ends heard by the recogniser
    found = []

    def add(kind, i, j, conf, reason, sure=False):
        found.append({"type": kind, "i": i, "j": j, "confidence": conf, "reason": reason, "sure": sure})

    def pause_before(k):
        """Longest break between live word k and the live word before it (fillers and "sorry" do not fill it)."""
        prev = max((x for x in live if x < k), default=None)
        if prev is None:
            return 0.0
        return max(words[x + 1]["start"] - words[x]["end"] for x in range(prev, k))

    def sentence_start(k):
        """First word of the sentence or breath group that word k belongs to."""
        while k > 0 and (k - 1) not in ends and (k - 1) not in sorry and words[k]["start"] - words[k - 1]["end"] < 0.6:
            k -= 1
        return k

    # 1. Restarts. For every fresh start after a break, was the same sentence already attempted just before?
    for p in range(1, len(live)):
        j, before = live[p], live[p - 1]
        marked = any(before < s < j for s in sorry)
        gap = pause_before(j)
        if not marked and gap < 0.3:
            continue
        q = p
        while q < len(live) - 1 and toks[live[q]] in _OPENERS:
            q += 1
        ahead = [toks[k] for k in live[q:q + 32]]
        best = None
        for s in range(p - 1, max(-1, p - 41), -1):
            i = live[s]
            if words[j]["start"] - words[i]["start"] > 60:
                break
            if toks[i] in _OPENERS:
                continue
            tried = live[s:p]
            if sum(1 for k in tried if k in ends) > 2:
                break  # further back is an earlier, finished sentence
            if not any(_alike(toks[i], y) for y in ahead[:2]):
                continue
            hits = _matches([toks[k] for k in tried], ahead[:len(tried) + 6])
            cover = hits / len(tried)
            # "indha maadhiri tips and tricks-kku … indha maadhiri updates-kku": two words are enough for a short, open phrase.
            short = gap >= 0.35 and before not in ends and 2 <= len(tried) <= 6 and len(ahead) > 1 and [toks[k] for k in tried[:2]] == ahead[:2]
            if hits >= (2 if marked or short else 3) and (cover >= 0.5 or short) and (best is None or cover * hits >= best[1] * best[2]):
                best = (i, cover, hits)
        if best is None:
            continue
        i, cover, hits = best
        restarted = cover < 0.5
        while i > 0 and j - 1 > i and (i - 1) not in ends and _alike(toks[i - 1], toks[j - 1]) and toks[i - 1]:
            i, j = i - 1, j - 1  # the new attempt began a word earlier, before a short breath: "Hi … friends, namma"
        finished = before in ends
        if marked:
            conf = 0.95
        elif gap >= 1.0:
            conf = 0.9
            if finished:
                # The recogniser puts full stops after abandoned sentences too. Nearly the same long sentence, from
                # its first word, after a real stop is a retake; shorter look-alikes may be two parallel points.
                whole = _alike(toks[i], ahead[0]) and hits >= 5 and cover >= 0.6 and gap >= 1.5
                conf = 0.86 if whole else 0.72
        elif gap >= 0.5:
            conf = 0.82 if not finished else 0.6
        else:
            conf = 0.6
        if restarted:
            conf = 0.8
        if conf < 0.86 and hits >= 6 and cover >= 0.85 and _alike(toks[i], ahead[0]):
            conf = 0.88  # the same full sentence, word for word: a second take, whatever the pause
        if marked and gap >= 1.5 and i - sentence_start(i) <= 4:
            i = sentence_start(i)  # after a real stop the whole sentence is taken again, not just its middle
        while i > 0 and toks[i - 1] in _OPENERS and (i - 1) not in ends and words[i]["start"] - words[i - 1]["end"] < 0.6:
            i -= 1
        add("blooper", i, j - 1, conf, 'Said "sorry" and started again' if marked else "Sentence given up and said again", conf >= 0.8)

    # 2. "Sorry" without a matching second attempt.
    done = {k for m in found if m["confidence"] >= AUTO_CONFIDENCE for k in range(m["i"], m["j"] + 1)}
    for k in sorted(sorry - done):
        if k - 1 in sorry:
            continue
        last = k
        while last + 1 in sorry:
            last += 1
        after = words[last + 1]["start"] - words[last]["end"] if last + 1 < n else 9.0
        before = words[k]["start"] - words[k - 1]["end"] if k else 9.0
        start = sentence_start(k)
        if after >= 0.4 or before >= 0.4:
            add("blooper", k, last, 0.92, "Said to the crew, not to the audience", True)
            if k - start and (k - 1) not in ends and after >= 0.8:
                add("blooper", start, k - 1, 0.8 if k - start <= 8 else 0.6, 'Unfinished sentence before "sorry"', k - start <= 8)
        else:
            add("blooper", k, last, 0.5, 'Says "sorry" here: check if it belongs')

    # 3. A lone cue between two pauses.
    groups, cur = [], []
    for k in range(n):
        if cur and words[k]["start"] - words[k - 1]["end"] >= 0.6:
            groups.append(cur)
            cur = []
        cur.append(k)
    groups.append(cur)
    for g, group in enumerate(groups):
        said = [k for k in group if k in live]
        if said and len(said) <= 2 and len(groups) > 1 and all(toks[k] in _CUES or raw[k] in _CUES for k in said) and g < len(groups) - 1:
            add("blooper", group[0], group[-1], 0.88, "Cue between takes", True)

    # 4. Pronoun slip.
    for a, b in zip(live, live[1:]):
        if ((toks[a], toks[b]) in _DATIVE or (raw[a], raw[b]) in _DATIVE) and a not in ends and not words[a].get("half"):
            add("stammer", a, b - 1, 0.9, "Wrong word, corrected at once", True)
        if (toks[a] in _POSSESSIVE or raw[a] in _POSSESSIVE) and (toks[b] in _SUBJECT or raw[b] in _SUBJECT) and a not in ends:
            add("stammer", a, b - 1, 0.86, "Wrong word, corrected at once", True)
    return found


def lingers(word):
    """A word that lasts far longer than it takes to say: often a half word or an "aa" is hiding in it."""
    return not word.get("sound") and word["end"] - word["start"] > max(0.45, 2.5 * _spoken_length(word["text"]))


def protect_last_take(ai, words, trusted):
    """
    The one mistake an editor never forgives is losing the good take. A longer stretch the AI wants gone
    must really be said again later in what stays (or contain a "sorry"); otherwise it becomes a suggestion.
    `trusted` is the strong model, which may also remove talk that is never repeated, such as chat with the crew,
    but not the final version of a line whose earlier attempts are being cut.
    """
    toks = ["" if w.get("sound") else norm(w.get("say") or romanize(w["text"])) for w in words]
    raw = [norm(w["text"]) for w in words]

    def spoken(span):
        return [toks[k] for k in span if toks[k] and not _FILLER.match(toks[k]) and toks[k] not in _OPENERS]

    def expendable(k, after):
        """May this single word go without losing meaning? Noise, cues, half words, or words said again at once."""
        t = toks[k]
        if words[k].get("sound") or words[k].get("half") or not t or _FILLER.match(t) or words[k]["text"].rstrip().endswith(("-", "–", "…")):
            return True
        if t in _SORRY or raw[k] in _SORRY or t in _CUES or raw[k] in _CUES:
            return True
        return any(_alike(t, x) or (len(t) >= 2 and x.startswith(t)) for x in after)

    def short_cut(m):
        """Splits a short AI cut into the parts that are safe; a real word that is never said again stays in."""
        after = [toks[k] for k in range(m["j"] + 1, min(len(words), m["j"] + 9)) if toks[k]][:4]
        span = list(range(m["i"], m["j"] + 1))
        keepers = [k for k in span if not expendable(k, after)]
        if len(span) > 1 and all(toks[k] in _REDUPLICATED or raw[k] in _REDUPLICATED or k in keepers for k in span) and keepers:
            keepers = span  # "oru oru stage-um": natural doubling, not a stutter
        weight = sum(_spoken_length(words[k]["text"]) for k in keepers)
        if not keepers or (trusted and weight < 0.22):  # the strong model may drop a small wrong word ("hip- knee")
            return [m]
        parts, run = [], []
        for k in [*span, None]:
            if k is not None and k not in keepers:
                run.append(k)
            elif run:
                parts.append({**m, "i": run[0], "j": run[-1]})
                run = []
        return parts or [{**m, "confidence": 0.5, "reason": "The AI wanted this out, but it is not said again: check"}]

    checked = []
    for m in ai:
        only_openers = all(toks[k] in _OPENERS for k in range(m["i"], m["j"] + 1))
        if only_openers and m["j"] + 1 < len(words) and words[m["j"] + 1]["start"] - words[m["j"]]["end"] < 0.3:
            checked.append({**m, "confidence": min(m["confidence"], 0.5)})  # "so idhe maadhiri": part of the sentence
        elif len(spoken(range(m["i"], m["j"] + 1))) < 4 and m["confidence"] >= AUTO_CONFIDENCE:
            checked += short_cut(m)
        else:
            checked.append(m)
    ai = checked

    gone, out = set(), []
    for m in ai:
        if m["confidence"] >= AUTO_CONFIDENCE:
            gone.update(range(m["i"], m["j"] + 1))
    for m in sorted(ai, key=lambda m: -m["i"]):  # last first: a protected take then vouches for the attempts before it
        span = range(m["i"], m["j"] + 1)
        said = spoken(span)
        if m["confidence"] >= AUTO_CONFIDENCE and len(said) >= 4 and not any(toks[k] in _SORRY or raw[k] in _SORRY for k in span):
            later = spoken(k for k in range(m["j"] + 1, min(len(words), m["j"] + 60)) if k not in gone)[: len(said) + 15]
            earlier = spoken(k for k in range(max(0, m["i"] - 60), m["i"]) if k in gone)
            again = _matches(said, later) / len(said) >= 0.5
            final = _matches(said, earlier) / len(said) >= 0.5
            if not again and (final or not trusted):
                m = {**m, "confidence": 0.5, "reason": "The AI wanted this out, but it is not said again: check"}
                gone.difference_update(span)
        out.append(m)
    return sorted(out, key=lambda m: m["i"])


def merge_mistakes(rules, ai, ai_ran, count, words=None):
    """
    AI verdicts first, rules second. When the AI heard the take and saw nothing wrong with a rule's
    guess, that guess is demoted to a suggestion (fillers excepted).
    """
    out, covered = [], set()
    if words is not None:
        ai = protect_last_take(ai, words, ai_ran)
    for m in ai:
        if m["j"] - m["i"] + 1 > max(12, count * 0.4) or covered & set(range(m["i"], m["j"] + 1)):
            continue  # one cut swallowing a big part of the script is a hallucination, not an edit
        out.append(m)
        if m["confidence"] >= AUTO_CONFIDENCE:
            covered.update(range(m["i"], m["j"] + 1))
    for m in sorted(rules, key=lambda m: (-m["confidence"], m["i"] - m["j"])):
        span = set(range(m["i"], m["j"] + 1))
        if span <= covered:
            continue
        if ai_ran and m["type"] != "filler" and "sound" not in m and not m.get("restored") and not m.get("sure"):
            m = {**m, "confidence": round(m["confidence"] * 0.8, 2)}
        out.append(m)
        if m["confidence"] >= AUTO_CONFIDENCE:
            covered |= span
    return sorted(out, key=lambda m: m["i"])


def _quietest(db, t, lo, hi):
    a, b = int(max(lo, t - 0.04) / HOP), int(min(hi, t + 0.04) / HOP)
    return float(t if b <= a or a >= len(db) else (a + int(np.argmin(db[a:b + 1]))) * HOP)


def word_span(words, i, j, db, duration):
    """Time range removing words i..j: from the end of the word before to the start of the word after."""
    a = words[i]["start"] if i == 0 else max(words[i - 1]["end"], words[i]["start"] - 0.12)
    b = words[j]["end"] if j == len(words) - 1 else min(words[j + 1]["start"], words[j]["end"] + 0.12)
    if i > 0:
        a = _quietest(db, a, words[i - 1]["end"] - 0.02, words[i]["start"] + 0.02)
    if j < len(words) - 1:
        b = _quietest(db, b, words[j]["end"] - 0.02, words[j + 1]["start"] + 0.02)
        # Still in the middle of a loud "uh": the next word was marked too early. Go to the real gap after it.
        near = db[int(b / HOP): int(b / HOP) + 12]
        if len(near) and near[0] - near.min() > 10 and near[0] > np.percentile(db, 90) - 18:
            b += int(np.argmin(near)) * HOP
    return max(0.0, a), min(duration, max(b, a + 0.02))


def mistake_cuts(mistakes, words, db, duration, cfg):
    cuts = []
    for m in mistakes:
        if not cfg["fillers" if m["type"] == "filler" else "mistakes"]:
            continue
        s, e = word_span(words, m["i"], m["j"], db, duration)
        cuts.append({"type": m["type"], "start": s, "end": e, "confidence": m["confidence"], "reason": m["reason"],
                     "from": m["i"], "to": m["j"], "text": " ".join(w["text"] for w in words[m["i"]:m["j"] + 1])})
    return cuts


def finalize_cuts(cuts, previous=None):
    """Sorted cuts with stable ids; the user's earlier on/off choices survive a re-analysis."""
    chosen = {c["id"]: c["enabled"] for c in previous or []}
    out = []
    for c in sorted(cuts, key=lambda c: (c["start"], c["end"])):
        cid = f"{c['type']}-{c['from']}-{c['to']}" if "from" in c else f"{c['type']}-{round((c['start'] + c['end']) * 50)}"
        out.append({**c, "id": cid, "start": round(c["start"], 3), "end": round(c["end"], 3),
                    "enabled": bool(chosen.get(cid, c["confidence"] >= AUTO_CONFIDENCE))})
    return out


# ───────────────────────────── keep-list ─────────────────────────────

def keep_segments(cuts, words, fps, total_frames, overrides=None, clips=None):
    """
    [(first_frame, last_frame_exclusive)] of source frames that stay.
    `overrides` maps word index → "keep" | "cut" (clicks in the transcript) and beats every cut.
    `clips` are the ranges cut or brought back by hand on the timeline (services/lanes.py) and beat everything.
    """
    keep = np.ones(total_frames, dtype=bool)

    def frames(s, e):
        return max(0, int(math.ceil(s * fps - 1e-6))), min(total_frames, int(math.floor(e * fps + 1e-6)))

    for c in cuts:
        if c["enabled"]:
            a, b = frames(c["start"], c["end"])
            keep[a:b] = False
    overrides = {int(k): v for k, v in (overrides or {}).items() if 0 <= int(k) < len(words)}
    for i, choice in overrides.items():
        if choice == "cut":
            prev_end = words[i - 1]["end"] if i else 0.0
            next_start = words[i + 1]["start"] if i + 1 < len(words) else words[i]["end"]
            a, b = frames(max(prev_end, words[i]["start"] - 0.08), min(next_start, words[i]["end"] + 0.08))
            keep[a:b] = False
    for i, choice in overrides.items():
        if choice == "keep":
            keep[max(0, int(math.floor(words[i]["start"] * fps))): int(math.ceil(words[i]["end"] * fps))] = True

    # Scraps: flash frames, and breaths / clicks stranded between cuts with no word in them.
    if words:
        mids = np.array([(w["start"] + w["end"]) / 2 * fps for w in words])
        for a, b in _runs(keep):
            has_word = bool(np.any((mids >= a) & (mids < b)))
            bounded = a > 0 or b < total_frames
            if bounded and not has_word and b - a < 0.4 * fps:
                keep[a:b] = False
            elif bounded and b - a < MIN_CLIP_FRAMES and not has_word:
                keep[a:b] = False
    for a, b, stays in clips or []:
        keep[max(0, int(a)):min(total_frames, int(b))] = bool(stays)
    segs = [(int(a), int(b)) for a, b in _runs(keep)]
    if clips and sum(b - a for a, b in segs) < 0.3 * fps:
        raise ValueError("Nothing would be left of the video. Bring back at least one clip.")
    return segs or [(0, total_frames)]


class TimeMap:
    """Source seconds ↔ edited seconds for one keep-list. Its clips can be in any order (services/reel.py)."""

    def __init__(self, segments, fps):
        self.fps, self.items, out = fps, [], 0
        for a, b in segments:
            self.items.append((a, b, out))
            out += b - a
        self.frames = out
        self.duration = out / fps

    def _at(self, t):
        """Number of the clip a source moment is in, else of the clip that follows it in the recording; None after the last one."""
        f, after = t * self.fps, None
        for i, (a, b, _) in enumerate(self.items):
            if a <= f < b:
                return i
            if f <= a and (after is None or a < self.items[after][0]):
                after = i
        for i, (a, b, _) in enumerate(self.items):
            if f == b:
                return i
        return after

    def to_edit(self, t):
        i = self._at(t)
        if i is None:  # after everything that was kept: where its last clip ends
            a, b, o = max(self.items)
            return (o + b - a) / self.fps
        a, b, o = self.items[i]
        return (o + min(b, max(a, t * self.fps)) - a) / self.fps

    def until(self, start, end):
        """Edited end of the source range that begins at `start`. It never runs on into a clip that was put in between."""
        i = self._at(start)
        if i is None:
            return self.to_edit(start)
        e = end * self.fps
        while i + 1 < len(self.items) and self.items[i][1] <= self.items[i + 1][0] < e:
            i += 1
        a, b, o = self.items[i]
        return (o + min(b, max(a, e)) - a) / self.fps

    def to_source(self, t):
        f = t * self.fps
        for a, b, o in self.items:
            if f < o + b - a:
                return (a + max(0.0, f - o)) / self.fps
        return self.items[-1][1] / self.fps

    def kept(self, start, end):
        """Fraction of a source range that survives."""
        s, e = start * self.fps, max(end, start + 1e-3) * self.fps
        return float(sum(max(0.0, min(e, b) - max(s, a)) for a, b, _ in self.items) / (e - s))

    def joints(self):
        return [round(o / self.fps, 3) for _, _, o in self.items[1:]]
