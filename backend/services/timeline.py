"""
REELIX — cut-list maths

A cut is {"id", "start", "end", "kind", "enabled", ...} in source-video seconds.
Everything that applies cuts (video export, SRT, Premiere XML, captions) goes
through these functions so they agree on the exact frame.
frontend/src/lib/roughCut.js mirrors keep_ranges() and caption filtering for the
live preview; tests/test_roughcut_parity.py holds the two together.
"""

import math

# Cut kinds that remove spoken words. Silence cuts never drop a word, even when
# a speech-API timestamp is slightly off and lands inside the pause.
SPEECH_KINDS = {"stutter", "retake", "filler", "noise", "manual"}
MIN_KEEP_FRAMES = 3  # a sliver this short between two cuts is a flash, not a shot


def _frame(t: float, fps: float) -> int:
    return int(math.floor(t * fps + 0.5))  # same rounding as JS Math.round


def keep_ranges(cuts: list, duration: float, fps: float) -> list:
    """[(first_frame, end_frame_exclusive)] of the source that survives the enabled cuts."""
    total = _frame(duration, fps)
    spans = sorted((max(0, _frame(c["start"], fps)), min(total, _frame(c["end"], fps)))
                   for c in cuts or [] if c.get("enabled", True))
    keeps, cursor = [], 0
    for a, b in spans:
        if b <= a:
            continue
        if a - cursor >= MIN_KEEP_FRAMES:
            keeps.append((cursor, a))
        cursor = max(cursor, b)
    if total - cursor >= MIN_KEEP_FRAMES or not keeps:
        keeps.append((cursor, max(total, cursor)))
    return [k for k in keeps if k[1] > k[0]]


def kept_seconds(keeps: list, fps: float) -> float:
    return sum(b - a for a, b in keeps) / fps


def map_time(t: float, keeps: list, fps: float) -> float:
    """Source seconds → edited seconds. A time inside a cut lands on the join."""
    f, out = t * fps, 0.0
    for a, b in keeps:
        if f < a:
            break
        out += min(f, b) - a
        if f <= b:
            break
    return out / fps


def word_is_cut(word: dict, cuts: list) -> bool:
    if word.get("start") is None or word.get("end") is None:
        return False
    mid = (word["start"] + word["end"]) / 2
    return any(c.get("enabled", True) and c.get("kind") in SPEECH_KINDS and c["start"] <= mid < c["end"]
               for c in cuts or [])


def _words_match_text(caption: dict) -> bool:
    words = caption.get("words") or []
    return bool(words) and len(words) == len((caption.get("translated_text") or "").split())


def visible_captions(captions: list, cuts: list) -> list:
    """
    Captions minus the words that were cut, still on source time.
    `estimated` captions (translations) have no true word times, so they are
    only removed when the whole card is cut.
    """
    out = []
    for c in captions or []:
        if c.get("estimated") or not _words_match_text(c):
            if not word_is_cut({"start": c.get("start", 0), "end": c.get("end", 0)}, cuts):
                out.append(c)
            continue
        kept = [w for w in c["words"] if not word_is_cut(w, cuts)]
        if len(kept) == len(c["words"]):
            out.append(c)
        elif kept:
            out.append({**c, "words": kept, "translated_text": " ".join(w["word"] for w in kept),
                        "start": max(c["start"], kept[0]["start"]) if c["words"][0] is not kept[0] else c["start"],
                        "end": min(c["end"], kept[-1]["end"]) if c["words"][-1] is not kept[-1] else c["end"]})
    return out


def edited_captions(captions: list, cuts: list, duration: float, fps: float) -> list:
    """Captions retimed onto the rough-cut timeline, ready to burn in or write as SRT."""
    if not any(c.get("enabled", True) for c in cuts or []):
        return captions
    keeps = keep_ranges(cuts, duration, fps)
    out = []
    for c in visible_captions(captions, cuts):
        start, end = map_time(c["start"], keeps, fps), map_time(c["end"], keeps, fps)
        if end - start < 1.0 / fps:
            continue
        words = [{**w, "start": round(map_time(w["start"], keeps, fps), 3),
                  "end": round(map_time(w["end"], keeps, fps), 3)} if isinstance(w, dict) and w.get("start") is not None
                 and w.get("end") is not None else w for w in c.get("words") or []]
        out.append({**c, "start": round(start, 3), "end": round(end, 3), "words": words})
    out.sort(key=lambda c: c["start"])
    for a, b in zip(out, out[1:]):
        gap = b["start"] - a["end"]
        if gap < 0.15:  # joins leave 1–3 frame holes that would make captions blink
            a["end"] = b["start"]
    return [{**c, "id": i} for i, c in enumerate(out, 1)]
