"""
REELIX — transcript → caption cards

  Tanglish  every spoken word respelled in Latin letters, one for one, so each
            word keeps its true start/end time. Nothing is translated.
  Tamil     the verbatim transcript in Tamil script.
  Others    translated sentence by sentence (never card by card, which loses the
            meaning), then laid back over the time the sentence was spoken.
"""

import re

from services.llm import LLMUnavailable, complete_json
from services.tamil import clean_token, dictionary, has_tamil, romanize
from services.timeline import word_is_cut

MAX_WORDS, MAX_CHARS, CARD_PAUSE = 4, 24, 0.45
CHUNK = 110

TANGLISH_SYSTEM = """You write Tanglish captions for Tamil Instagram reels: Tamil speech in English letters, spelled the way Chennai people type on WhatsApp.
You get numbered spoken words. Return each word respelled, ONE FOR ONE. Never translate, merge, split, reorder, correct or skip a word.
Rules:
- English words, even when written in Tamil script, get normal English spelling: வீடியோ → video, எடிட்டிங் → editing, கன்டென்ட் → content.
- An English word with a Tamil ending keeps both: வீடியோல → video la, சேனலுக்கு → channel ku, போஸ்ட்டை → post ah.
- Tamil words use simple, readable spelling: நான் → naan, இருக்கு → irukku, பண்ணலாம் → pannalaam, சொல்றேன் → solren, அப்புறம் → appuram, வேண்டாம் → venaam, என்ன → enna. No accents or diacritics.
- Spell the same word the same way every time. Keep punctuation. Lowercase except names, brands and acronyms (AI, Instagram, Premiere Pro).
- Numbers stay digits.
Also pick the punch words a viewer should notice (product, number, strong verb or noun), about one in every five words. Never pick fillers or pronouns.
Reply with JSON: {"words":{"<number>":"<tanglish>"},"emphasis":[<numbers>]}"""

EMPHASIS_SYSTEM = """You choose emphasis words for Instagram reel captions. From the numbered words pick the punch words a viewer should notice
(product, number, strong verb or noun), about one in every five. Never pick fillers or pronouns.
Reply with JSON: {"emphasis":[<numbers>]}"""


def _latin(text: str) -> str:
    text = romanize((text or "").strip())
    return re.sub(r"\s+", " ", text)


def to_tanglish(words: list) -> tuple:
    """(one Latin spelling per word, set of emphasised indexes, notice or None)."""
    spelled, emphasis, notice = [None] * len(words), set(), None
    for base in range(0, len(words), CHUNK):
        chunk = words[base:base + CHUNK]
        lines = "\n".join(f"{base + i}: {w['word']}" for i, w in enumerate(chunk))
        hints = {w: dictionary()[w] for w in (clean_token(x["word"]) for x in chunk) if w in dictionary()}
        user = lines + ("\n\nUsual spellings: " + ", ".join(f"{k}={v}" for k, v in hints.items()) if hints else "")
        try:
            data = complete_json(TANGLISH_SYSTEM, user)
        except LLMUnavailable as exc:
            notice = f"Tanglish spelling used the offline fallback for part of this video ({str(exc)[:160]})"
            continue
        got = data.get("words") if isinstance(data.get("words"), dict) else {}
        for i in range(len(chunk)):
            value = got.get(str(base + i))
            if isinstance(value, str) and value.strip():
                spelled[base + i] = _latin(value)
        emphasis |= _indexes(data, base, len(chunk))
    return [s or _latin(w["word"]) for s, w in zip(spelled, words)], emphasis, notice


def _indexes(data: dict, base: int, size: int) -> set:
    out = set()
    for v in data.get("emphasis") or []:
        try:
            if base <= int(v) < base + size:
                out.add(int(v))
        except (TypeError, ValueError):
            pass
    return out


def pick_emphasis(words: list) -> set:
    out = set()
    for base in range(0, len(words), 300):
        chunk = words[base:base + 300]
        try:
            data = complete_json(EMPHASIS_SYSTEM, "\n".join(f"{base + i}: {w['word']}" for i, w in enumerate(chunk)))
        except LLMUnavailable:
            break
        out |= _indexes(data, base, len(chunk))
    return out


def split_multiword(words: list) -> list:
    """'video la' became two caption words: share the spoken time between them by length."""
    out = []
    for w in words:
        parts = w["word"].split()
        if len(parts) <= 1:
            out.append(w)
            continue
        total, t, span = sum(len(p) for p in parts), w["start"], w["end"] - w["start"]
        for p in parts:
            d = span * len(p) / total
            out.append({**w, "word": p, "start": round(t, 3), "end": round(t + d, 3)})
            t += d
    return out


def build_cards(words: list, cuts: list) -> list:
    """
    Groups words into short cards that break where the speaker breathes.
    Card size counts only the words that survive the rough cut; cut words stay
    inside their card so re-enabling them later brings them straight back.
    """
    cards, cur, kept = [], [], []

    def flush():
        nonlocal cur, kept
        if cur:
            cards.append(cur)
        cur, kept = [], []

    prev = None
    for w in words:
        gone = word_is_cut(w, cuts)
        if not gone and kept:
            text = " ".join(x["word"] for x in kept)
            if (len(kept) >= MAX_WORDS or len(text) + len(w["word"]) + 1 > MAX_CHARS
                    or (prev and w["start"] - prev["end"] > CARD_PAUSE)
                    or kept[-1]["word"].endswith((".", "?", "!", "।"))
                    or (kept[-1]["word"].endswith((",", ";", ":")) and len(kept) >= 2)):
                flush()
        cur.append(w)
        if not gone:
            kept.append(w)
        prev = w
    flush()

    out = []
    for i, card in enumerate(cards, 1):
        out.append({
            "id": i, "start": card[0]["start"], "end": card[-1]["end"],
            "source_text": " ".join(dict.fromkeys(w.get("source", w["word"]) for w in card)),
            "translated_text": " ".join(w["word"] for w in card),
            "keywords": list(dict.fromkeys(clean_token(w["word"]) for w in card if w.get("emphasis"))),
            "words": [{"word": w["word"], "start": w["start"], "end": w["end"]} for w in card],
        })
    for a, b in zip(out, out[1:]):
        if 0 < b["start"] - a["end"] < 0.3:  # hold through short breaths instead of blinking
            a["end"] = b["start"]
    return out


def sentences(words: list, cuts: list) -> list:
    """Surviving words grouped into sentences for translation."""
    out, cur = [], []
    for w in words:
        if word_is_cut(w, cuts):
            continue
        if cur and (cur[-1]["word"].endswith((".", "?", "!")) or w["start"] - cur[-1]["end"] > 0.7 or len(cur) >= 22):
            out.append(cur)
            cur = []
        cur.append(w)
    return out + ([cur] if cur else [])


def translate_cards(words: list, cuts: list, language: str) -> tuple:
    """Sentence-level translation with word times estimated across the spoken words."""
    sents = sentences(words, cuts)
    system = (f"You translate a Tamil-English (Tanglish) reel transcript into natural, punchy {language} captions. "
              "Each numbered line is one spoken sentence; use the neighbouring lines as context. Keep the meaning, tone, names, "
              "numbers and technical words. Do not add, merge or drop lines. "
              'Also give 1-2 emphasis words copied exactly from each translation. '
              'Reply with JSON: {"lines":{"<number>":{"text":"...","emphasis":["..."]}}}')
    got = {}
    for base in range(0, len(sents), 40):
        chunk = sents[base:base + 40]
        data = complete_json(system, "\n".join(f"{base + i}: {' '.join(w['word'] for w in s)}" for i, s in enumerate(chunk)))
        if isinstance(data.get("lines"), dict):
            got.update(data["lines"])

    timed, missing = [], 0
    for i, sent in enumerate(sents):
        line = got.get(str(i))
        text = (line.get("text") if isinstance(line, dict) else line) or ""
        tokens = str(text).split()
        if not tokens:
            missing += 1
            tokens = [w["word"] for w in sent]
        marks = {clean_token(t) for e in (line.get("emphasis") or [] if isinstance(line, dict) else []) for t in str(e).split()}
        timed += spread_over(tokens, sent, marks)
    cards = build_cards(timed, [])
    for c in cards:
        c["estimated"] = True
    notice = f"{missing} line(s) could not be translated and stay in the spoken language" if missing else None
    return cards, notice


def spread_over(tokens: list, spoken: list, marks: set) -> list:
    """Places translated tokens over the time the original words were actually being spoken."""
    spans = [(w["start"], w["end"]) for w in spoken]
    total = sum(b - a for a, b in spans)
    weights = [len(t) + 1 for t in tokens]

    def at(x):
        for a, b in spans:
            if x <= b - a:
                return a + x
            x -= b - a
        return spans[-1][1]

    out, done, whole = [], 0, sum(weights)
    for t, w in zip(tokens, weights):
        s, e = at(total * done / whole), at(total * (done + w) / whole)
        out.append({"word": t, "start": round(s, 3), "end": round(max(e, s + 0.02), 3), "emphasis": clean_token(t) in marks})
        done += w
    return out


def build_captions(words: list, cuts: list, target_language: str) -> tuple:
    """(caption cards, [notices])"""
    target = (target_language or "Tanglish").strip()
    key = target.lower()
    if not words:
        return [], []
    speech_is_english = not any(has_tamil(w["word"]) for w in words) and all(w["word"].isascii() for w in words)

    if key == "tanglish":
        spelled, emphasis, notice = to_tanglish(words)
        cards = [{**w, "word": s, "source": w["word"], "emphasis": i in emphasis}
                 for i, (w, s) in enumerate(zip(words, spelled))]
        return build_cards(split_multiword(cards), cuts), [notice] if notice else []

    if key == "tamil" and any(has_tamil(w["word"]) for w in words):
        emphasis = pick_emphasis(words)
        return build_cards([{**w, "emphasis": i in emphasis} for i, w in enumerate(words)], cuts), []

    if key == "english" and speech_is_english and not _looks_tanglish(words):
        emphasis = pick_emphasis(words)
        return build_cards([{**w, "emphasis": i in emphasis} for i, w in enumerate(words)], cuts), []

    cards, notice = translate_cards(words, cuts, target)
    return cards, [notice] if notice else []


TANGLISH_MARKERS = {"naan", "nee", "neenga", "enna", "irukku", "iruku", "illa", "namma", "intha", "indha", "antha", "andha",
                    "ippo", "appo", "epdi", "eppadi", "panna", "pannu", "pannunga", "romba", "vandhu", "vanthu", "oru",
                    "athu", "adhu", "ithu", "idhu", "venum", "sollu", "paarunga", "nalla", "la", "da", "aama"}


def _looks_tanglish(words: list) -> bool:
    """Some engines write Tamil in Latin letters; that still needs translating for English captions."""
    return sum(clean_token(w["word"]) in TANGLISH_MARKERS for w in words) >= max(2, 0.08 * len(words))
