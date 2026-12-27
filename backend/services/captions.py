"""REELIX — turns kept words into Reels caption cards, and carries edited cards across a re-cut."""

import json
import re

from services.llm import ask_json
from services.tanglish import has_tamil, romanize

LOOSE_ENDINGS = {"oda", "ode", "kku", "ku", "la", "nnu", "nu"}  # Tamil endings the recogniser sometimes splits off


def is_direct(target, language):
    """True when captions are the spoken words themselves (1:1 timing) rather than a translation."""
    t = (target or "Tanglish").strip().lower()
    return t == "tanglish" or (t == "tamil" and language in ("ta", "")) or (t == "english" and language == "en")


def display_word(word, target):
    text = word.get("say") or word["text"]
    if (target or "").strip().lower() == "tamil":
        return word["text"]
    return romanize(text) if has_tamil(text) else text


def _tidy(text):
    """Reels captions carry no full stops or commas; ? and ! stay."""
    return re.sub(r"^[\"'“”‘’(\[]+|[.,;:।\"'“”‘’)\]\-–—…]+$", "", text.strip())


def timed_words(words, tmap, target):
    """Kept words on the edited timeline: [{word, start, end, wid, stop}]."""
    out = []
    for i, w in enumerate(words):
        if w.get("sound"):
            continue  # an umm the editor chose to keep is heard, not captioned
        if tmap.kept(w["start"], w["end"]) < 0.5:
            continue
        s, e = tmap.to_edit(w["start"]), tmap.to_edit(w["end"])
        shown = display_word(w, target)
        pieces = [p for p in (_tidy(p) for p in shown.split()) if p]
        if len(pieces) == 1 and pieces[0].lower().strip("-") in LOOSE_ENDINGS and out and out[-1]["wid"] == i - 1 and not out[-1]["stop"]:
            out[-1]["word"] += "-" + pieces[0].strip("-")  # "guidance" + "oda" is one word
            out[-1]["end"] = e
            continue
        total = sum(len(p) for p in pieces) or 1
        for k, p in enumerate(pieces):
            d = (e - s) * len(p) / total
            out.append({"word": p, "start": s, "end": s + d, "wid": i, "key": bool(w.get("key")),
                        "stop": k == len(pieces) - 1 and bool(re.search(r"[.?!।]$", w["text"].strip()) or re.search(r"[.?!]$", shown.strip()))})
            s += d
    return out


def phrases(timed, words, pause=0.55):
    """
    Splits at sentence ends and at pauses the speaker made, so a card never bridges two thoughts.
    Pauses are read from the source take: the rough cut has already removed them from the edit.
    """
    def paused(a, b):
        spoken = sum(w["end"] - w["start"] for w in words[a + 1:b])
        return words[b]["start"] - words[a]["end"] - spoken > pause
    group, out = [], []
    for i, w in enumerate(timed):
        group.append(w)
        if i + 1 == len(timed) or w["stop"] or paused(w["wid"], timed[i + 1]["wid"]):
            out.append(group)
            group = []
    return out


def balanced(words, max_words=3, max_chars=24):
    """
    Splits a phrase into cards that read at a glance: at most `max_words`, about `max_chars` wide, evenly
    filled, and without a lone short word left over ("work / aagum" becomes "important-aa / work aagum").
    """
    n = len(words)
    best = [0.0] + [None] * n  # cheapest layout of the first k words, and where its last card starts
    start = [0] * (n + 1)
    for k in range(1, n + 1):
        for a in range(max(0, k - max_words), k):
            chars = sum(len(w["word"]) + 1 for w in words[a:k]) - 1
            cost = best[a] + 2.0 + 0.6 * (max_words - (k - a))
            cost += 1.5 * max(0, chars - max_chars) if k - a > 1 else (3.0 if chars < 9 and n > 1 else 0.6)
            if best[k] is None or cost < best[k]:
                best[k], start[k] = cost, a
    cards, k = [], n
    while k:
        cards.append(words[start[k]:k])
        k = start[k]
    return cards[::-1]


def _card(words, source):
    keys = [w["word"] for w in words if w.get("key")]
    return {"start": words[0]["start"], "end": words[-1]["end"], "source_text": source,
            "translated_text": " ".join(w["word"] for w in words),
            "keywords": [re.sub(r"[^\w\u0B80-\u0BFF]", "", k) for k in keys[:1]],
            "words": [{k: w[k] for k in ("word", "start", "end", "wid") if k in w} for w in words]}


def finish(cards, duration, hold=0.25):
    """Sort, number, round, and hold each card until the next one when the gap is tiny (no flicker)."""
    cards = sorted((c for c in cards if c["translated_text"].strip()), key=lambda c: c["start"])
    for i, c in enumerate(cards):
        nxt = cards[i + 1]["start"] if i + 1 < len(cards) else duration
        if 0 <= nxt - c["end"] <= hold or c["end"] > nxt:
            c["end"] = nxt
        c["end"] = max(c["end"], c["start"] + 0.05)
        c["start"], c["end"], c["id"] = round(c["start"], 3), round(c["end"], 3), i + 1
        for w in c["words"]:
            w["start"], w["end"] = round(w["start"], 3), round(w["end"], 3)
    return cards


def build(words, tmap, target, language, only=None, max_words=3):
    """Cards for all kept words, or just the word indices in `only`. Returns (cards, warning)."""
    timed = timed_words(words, tmap, target if is_direct(target, language) else "Tamil")
    if only is not None:
        timed = [w for w in timed if w["wid"] in only]
    groups = phrases(timed, words)
    if is_direct(target, language):
        return [_card(c, " ".join(words[i]["text"] for i in dict.fromkeys(w["wid"] for w in c)))
                for g in groups for c in balanced(g, max_words)], None

    # Translation: keep phrases short enough that the subtitle stays in step with the voice.
    units = []
    for g in groups:
        parts = -(-len(g) // 9)
        size = -(-len(g) // parts)
        units += [g[i:i + size] for i in range(0, len(g), size)]
    lines = {str(i): " ".join(w["word"] for w in u) for i, u in enumerate(units)}
    result, failed = {}, None
    keys = list(lines)
    for at in range(0, len(keys), 120):
        reply, engine = ask_json(
            f"Translate the spoken lines of an Instagram Reel into natural, conversational {target}, the way a native creator "
            "would say it. Lines are consecutive parts of one talk: use the whole context, but keep each line's meaning in its own "
            "line. Keep names, brands and technical words. Add nothing, skip nothing. For every line also pick the one most "
            'important word of your translation.\nReturn JSON {"lines": {"0": {"text": "...", "key": "..."}, ...}}\n\nLines:\n'
            + json.dumps({k: lines[k] for k in keys[at:at + 120]}, ensure_ascii=False))
        if reply is None or not isinstance(reply.get("lines"), dict):
            failed = engine if reply is None else "unexpected AI reply"
            continue
        result.update(reply["lines"])
    cards, missing = [], 0
    for i, u in enumerate(units):
        item = result.get(str(i))
        text = (item.get("text") if isinstance(item, dict) else item) or ""
        if not text.strip():
            missing += 1
            text = romanize(lines[str(i)])
        key = str(item.get("key") or "") if isinstance(item, dict) else ""
        toks = [t for t in (_tidy(t) for t in text.split()) if t]
        total, pos = sum(len(t) + 1 for t in toks) or 1, u[0]["start"]
        span = u[-1]["end"] - u[0]["start"]
        timed_u = []
        for t in toks:
            d = span * (len(t) + 1) / total
            timed_u.append({"word": t, "start": pos, "end": pos + d, "key": t.lower() == _tidy(key).lower()})
            pos += d
        source = " ".join(words[k]["text"] for k in dict.fromkeys(w["wid"] for w in u))
        cards += [_card(c, source) for c in balanced(timed_u, max_words, 24)]
    warning = f"{missing} line(s) could not be translated and are shown in Tanglish. {failed or ''}".strip() if missing else None
    return cards, warning


def carry_over(cards, old, new):
    """
    Moves the editor's cards from the old edited timeline to the new one through source time.
    Text edits, highlights and roto flags survive; cards whose footage was cut disappear.
    """
    out = []
    for c in cards:
        a, b = old.to_source(c["start"]), old.to_source(max(c["start"], c["end"] - 1e-3))
        toks = (c.get("translated_text") or "").split()
        timed = c.get("words") or []
        moved = {k: v for k, v in c.items() if k not in ("start", "end", "words")}
        if timed and len(timed) == len(toks):
            kept = []
            for w, t in zip(timed, toks):
                s, e = old.to_source(w["start"]), old.to_source(max(w["start"], w["end"] - 1e-3))
                if new.kept(s, e) >= 0.5:
                    kept.append((t, {**w, "start": new.to_edit(s), "end": new.to_edit(e)}))
            if not kept:
                continue
            moved.update(translated_text=" ".join(t for t, _ in kept), words=[w for _, w in kept])
        else:
            if new.kept(a, b) < 0.3:
                continue
            moved["words"] = []
        moved["start"], moved["end"] = new.to_edit(a), new.to_edit(b)
        if moved["words"]:
            moved["start"] = min(moved["start"], moved["words"][0]["start"]) if len(moved["words"]) == len(timed) else moved["words"][0]["start"]
            moved["end"] = max(moved["words"][-1]["end"], moved["end"] if len(moved["words"]) == len(timed) else 0)
        if moved["end"] - moved["start"] < 0.04:
            continue
        out.append(moved)
    return out
