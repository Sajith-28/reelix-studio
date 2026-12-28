"""REELIX — turns kept words into Reels caption cards, and carries edited cards across a re-cut."""

import json
import re

from services.llm import _ask_groq, ask_json
from services.tanglish import has_tamil, romanize

MOST_WORDS, MOST_CHARS, ROOM = 7, 44, 60  # ROOM: the most letters when the thought needs them; what one frame may hold; the player lays it out in two or three rows
# Words that lean on the next one: a caption must not end with them …
LEANS_ON = set("""oru intha indha antha andha entha endha enga engal enna en un unga avanga romba konjam niraiya nalla nallaa ellaa ella ovvoru innum adhe athe athae
    first second third old new adult kids big small free full best more very most so and or but the a an of to in on at for with from by my your our his her their this that these those is are was were be
    can will would should not no if when because than then as ஒரு இந்த அந்த எந்த ரொம்ப கொஞ்சம் நிறைய எல்லா நல்ல என் உன் எங்க உங்க அதே ஒவ்வொரு""".split())
# … nor may the next one begin with these, which complete the word before them.
COMPLETES = re.compile(r"^(iruk|irukk|irund|irunth|irunt|illa|pann|pand|panr|pannr|maath|maadh|madhi|mathi|vanthu|vandhu|thaan|dhaan|than$|dhan$|kooda|koodaa|mattum|maari|aagum|aaguthu|aachu|"
                       r"poguthu|pogudhu|pochu|solr|sonn|mudiy|venum|vendum|kuduk|kudut|pottiru|vachi|kitta|oda$|kaaga|varaikkum|la$|ku$|kku$|nu$|gb$|tb$|rs$|rupees$|percent$|இரு|இல்ல|பண்|மாதிரி|வந்து|தான்|கூட|மட்டும்|முடி|வேணும்|குடு)", re.I)
# Finite verbs and closing words: a thought ends here
CLOSES = re.compile(r"(irukku|iruku|irukkum|irukkaanga|irukanga|irunthathu|irundhuchu|irundhadhu|irunthuchu|aanga|raanga|kkom|kirom|rom|nom|ttom|ttaanga|chu|poguthu|pogudhu|illa|illai|vanthu|vandhu|mudiyum|venum|vendum|"
                    r"இருக்கு|இருக்காங்க|இருந்தது|றாங்க|ட்டோம்|ச்சு|க்கோம்|இல்ல)$", re.I)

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
        s, e = tmap.to_edit(w["start"]), tmap.until(w["start"], w["end"])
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
                        "soft": k == len(pieces) - 1 and bool(re.search(r"[,;:–—]$", w["text"].strip())),
                        "stop": k == len(pieces) - 1 and bool(re.search(r"[.?!।]$", w["text"].strip()) or re.search(r"[.?!]$", shown.strip()))})
            s += d
    return out


def phrases(timed, words, pause=0.55):
    """
    Splits at sentence ends and at pauses the speaker made, so a card never bridges two thoughts.
    Pauses are read from the source take: the rough cut has already removed them from the edit.
    """
    def paused(a, b):
        if words[b]["start"] < words[a]["start"]:
            return True  # another recording
        spoken = sum(w["end"] - w["start"] for w in words[a + 1:b])
        return words[b]["start"] - words[a]["end"] - spoken > pause
    group, out = [], []
    for i, w in enumerate(timed):
        group.append(w)
        # in the edit its neighbour can be somewhere else altogether, when clips have changed places
        if i + 1 == len(timed) or w["stop"] or not -0.2 <= timed[i + 1]["start"] - w["end"] <= 1.5 or paused(w["wid"], timed[i + 1]["wid"]):
            out.append(group)
            group = []
    return out


def balanced(words, max_words=MOST_WORDS, max_chars=MOST_CHARS):
    """
    Splits a phrase into cards that each say something, without asking anyone: a card ends where a verb or a comma closes a
    thought, never between words that belong together, and nothing is left standing alone.
    """
    n = len(words)

    def ending(k):
        """What it costs to end a card after word k."""
        if k >= n:
            return 0.0
        last, nxt = words[k - 1], words[k]
        cost = 2.4
        if last.get("soft"):
            cost -= 2.2
        if CLOSES.search(last["word"]):
            cost -= 1.8
        if last["word"].lower().strip("-") in LEANS_ON or re.fullmatch(r"\d+", last["word"]):
            cost += 3.0
        if COMPLETES.match(nxt["word"]):
            cost += 3.0
        return cost
    best, start = [0.0] + [None] * n, [0] * (n + 1)  # cheapest layout of the first k words, and where its last card starts
    for k in range(1, n + 1):
        for a in range(max(0, k - max_words), k):
            size, chars = k - a, sum(len(w["word"]) + 1 for w in words[a:k]) - 1
            cost = best[a] + ending(k) + {1: 2.6 if chars < 12 else 1.4, 2: 0.7, 7: 0.8}.get(size, 0.0)
            cost += 1.5 * max(0, chars - max_chars) if size > 1 else 0
            if best[k] is None or cost < best[k]:
                best[k], start[k] = cost, a
    cards, k = [], n
    while k:
        cards.append(words[start[k]:k])
        k = start[k]
    return cards[::-1]


ASK = """Cut this talk from an Instagram Reel into on-screen captions. It is Tamil written in English letters, mixed with English. Each caption is shown alone on the screen, so each one must carry a complete little thought.

Rules
1. Every caption has 2 to 7 words. Count them. A sentence of up to 7 words stays whole.
2. A longer sentence is cut into several captions where a speaker would breathe: after a clause, after "who/where/when", after an item of a list.
3. Words that belong together stay together: adjective + noun (old age people-kkum), noun + verb (jump panrathu, enjoy pannittu irukkaanga), number + unit, names, "first day maathiri".
4. Never end a caption on a word that points to the next one (intha, oru, romba, ellaa, enga, adult ...), and never start one with the leftover of the previous thought.
5. Copy every word exactly, in order. Add nothing, leave nothing out, correct nothing.

Example
Talk: naanga innaikku new shop ku vanthirukkom inga ellaa models um kammi vilaiyila kidaikkuthu neenga oru vaatti vanthu paarunga.
{"captions": ["naanga innaikku new shop ku vanthirukkom", "inga ellaa models um", "kammi vilaiyila kidaikkuthu", "neenga oru vaatti vanthu paarunga"]}

Return only JSON like the example.

Talk: """


def _asked(words):
    """Numbers of the words that end a thought, from an AI that reads the talk; None when no answer can be trusted."""
    bare = lambda t: re.sub(r"[^\w\u0B80-\u0BFF]", "", t).lower()  # noqa: E731
    prompt = ASK + " ".join(w["word"] + ("." if w["stop"] else "," if w.get("soft") else "") for w in words)
    # Groq answers in seconds and leaves the few daily Gemini requests for finding mistakes in the recording.
    for ask in (lambda: _ask_groq(prompt, []), lambda: ask_json(prompt, patience=10.0, quick=True)[0]):
        got = (ask() or {}).get("captions")
        if not isinstance(got, list):
            continue
        ends, seen = [], []
        for line in got:
            seen += [t for t in str(line).split() if bare(t)]
            ends.append(len(seen) - 1)
        # Its words only show where to cut. One word more or less and all the places after it would be wrong.
        if len(seen) == len(words) and sum(bare(a) == bare(b["word"]) for a, b in zip(seen, words)) >= 0.95 * len(words):
            return set(ends)
    return None


def by_meaning(timed, words, asked=True):
    """
    Cards of whole thoughts, the way a person would caption a reel: "old age people-kkum pudikkira maathiri irunthathu" stays
    together instead of being cut after every third word. Without an answer from the AI the splitter above does it.
    """
    cards, groups, at = [], phrases(timed, words, 1.1), 0
    while at < len(groups):
        part, n = [], 0
        while at < len(groups) and (not part or n + len(groups[at]) <= 240):  # a long talk is asked for in parts
            part.append(groups[at])
            n += len(groups[at])
            at += 1
        ends = _asked([w for g in part for w in g]) if asked and n > 3 else None
        i = 0
        for g in part:
            card = []
            for w in g:
                card.append(w)
                if ends is not None and i in ends and w is not g[-1]:
                    cards.append(card)
                    card = []
                i += 1
            cards.append(card)
    out = []
    for c in cards:
        fits = len(c) <= MOST_WORDS and sum(len(w["word"]) + 1 for w in c) <= ROOM + 1
        out += [c] if fits and (asked and len(c) > 1 or len(c) < 4) else balanced(c)
    return _together(_mended(_whole(out)))


def _whole(cards):
    """A sentence that fits on one card is one card, whoever thought otherwise."""
    out, sentence = [], []
    for i, c in enumerate(cards):
        sentence.append(c)
        if i + 1 == len(cards) or c[-1]["stop"] or cards[i + 1][0]["start"] - c[-1]["end"] >= 0.5:
            words = [w for x in sentence for w in x]
            fits = len(words) <= MOST_WORDS and sum(len(w["word"]) + 1 for w in words) <= ROOM + 1
            out += [words] if fits else sentence
            sentence = []
    return out


def _mended(cards):
    """Where a cut pulls apart words that belong together (adult / tickets-kku, first day / maathiri illa), both cards are split again."""
    out = []
    for c in cards:
        if out and not out[-1][-1]["stop"] and c[0]["start"] - out[-1][-1]["end"] < 0.5 and (
                out[-1][-1]["word"].lower() in LEANS_ON or COMPLETES.match(c[0]["word"])):
            again = balanced([*out[-1], *c])
            if not any(a[-1]["word"].lower() in LEANS_ON or COMPLETES.match(b[0]["word"]) for a, b in zip(again, again[1:])):
                out[-1:] = again
                continue
        out.append(c)
    return out


def _together(cards):
    """A single small word joins its neighbour when both are part of one sentence and there is room."""
    out = []
    for c in cards:
        if out and not out[-1][-1]["stop"] and (len(c) == 1 or len(out[-1]) == 1) and len(out[-1]) + len(c) <= MOST_WORDS and \
                sum(len(w["word"]) + 1 for w in (*out[-1], *c)) <= ROOM and c[0]["start"] - out[-1][-1]["end"] < 0.5:
            out[-1] = [*out[-1], *c]
        else:
            out.append(c)
    return out


def regroup(cards, words=None):
    """Existing cards grouped again by meaning. Every word keeps its text, time and look; cards behind the person stay as they are."""
    fixed = [c for c in cards if c.get("behind") or c.get("line") or c.get("own")]  # text on a line of its own was put there by hand
    timed = []
    for c in cards:
        if c.get("behind") or c.get("line") or c.get("own"):
            continue
        toks, own = (c.get("translated_text") or "").split(), c.get("words") or []
        if len(own) != len(toks):  # retyped by hand: spread the words over the card
            span = (c["end"] - c["start"]) / max(1, len(toks))
            own = [{"start": c["start"] + i * span, "end": c["start"] + (i + 1) * span} for i in range(len(toks))]
        keys = {k.lower() for k in c.get("keywords") or []}
        for t, w in zip(toks, own):
            spoken = words[w["wid"]]["text"].strip() if words and isinstance(w.get("wid"), int) and 0 <= w["wid"] < len(words) else t
            timed.append({**w, "word": t, "key": re.sub(r"[^\w\u0B80-\u0BFF]", "", t).lower() in keys, "picked": bool(c.get("chosen")), "soft": spoken[-1:] in ",;:", "stop": spoken[-1:] in ".?!।"})
    if not timed:
        return cards
    timed.sort(key=lambda w: w["start"])
    for a, b in zip(timed, timed[1:]):
        if a.get("wid") is not None and a.get("wid") == b.get("wid"):  # "thank you" can be one spoken word: only its last part ends anything
            a["stop"] = a["soft"] = False
    clock = [{"start": w["start"], "end": w["end"], "text": w["word"]} for w in timed]
    own = [w.get("wid") for w in timed]
    for i, w in enumerate(timed):
        w["wid"] = i
    out = []
    for card in by_meaning(timed, clock):
        made = _card(card, " ".join(w["word"] for w in card))
        if any(w["picked"] for w in card):  # the editor chose the special words of one of them
            made["chosen"] = True
        made["keywords"] = [re.sub(r"[^\w\u0B80-\u0BFF]", "", w["word"]) for w in card if w["key"]]  # every highlight stays
        for w, full in zip(made["words"], card):
            w.pop("wid", None)
            if own[full["wid"]] is not None:
                w["wid"] = own[full["wid"]]
            if full.get("look"):
                w["look"] = full["look"]
            if full.get("em") or (made.get("chosen") and full["key"] and not full["picked"]):
                w["em"] = True
        out.append(made)
    return finish([*out, *({**c, "words": c.get("words") or []} for c in fixed)], max(c["end"] for c in cards))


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
        # only a card on the same text line can be in its way
        nxt = next((n["start"] for n in cards[i + 1:] if (n.get("line") or 0) == (c.get("line") or 0)), duration)
        if 0 <= nxt - c["end"] <= hold or c["end"] > nxt:
            c["end"] = nxt
        c["end"] = max(c["end"], c["start"] + 0.05)
        c["start"], c["end"], c["id"] = round(c["start"], 3), round(c["end"], 3), i + 1
        for w in c["words"]:
            w["start"], w["end"] = round(w["start"], 3), round(w["end"], 3)
    return cards


def build(words, tmap, target, language, only=None, asked=True, thoughts=False):
    """
    Cards for all kept words, or just the word indices in `only`. `asked`: let the AI find the thoughts; for a few words that came
    back it is not worth it, `thoughts` asks nevertheless. Returns (cards, warning).
    """
    asked = asked and (only is None or thoughts)
    timed = timed_words(words, tmap, target if is_direct(target, language) else "Tamil")
    if only is not None:
        timed = [w for w in timed if w["wid"] in only]
    if is_direct(target, language):
        return [_card(c, " ".join(words[i]["text"] for i in dict.fromkeys(w["wid"] for w in c)))
                for c in by_meaning(timed, words, asked)], None

    # Translation: keep phrases short enough that the subtitle stays in step with the voice.
    units = by_meaning(timed, words, asked)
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
        cards += [_card(c, source) for c in balanced(timed_u)]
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
        if c.get("own") or (c.get("source_text") == "" and not any("wid" in w for w in c.get("words") or [])):
            # The editor wrote it: nothing that was said, so no cut takes words out of it. It keeps its length.
            start = new.to_edit(a)
            end, by = min(new.duration, start + c["end"] - c["start"]), start - c["start"]
            if end - start >= 0.1:
                out.append({**c, "start": start, "end": end, "words": [{**w, "start": w["start"] + by, "end": min(end, w["end"] + by)} for w in c.get("words") or []]})
            continue
        toks = (c.get("translated_text") or "").split()
        timed = c.get("words") or []
        moved = {k: v for k, v in c.items() if k not in ("start", "end", "words")}
        if timed and len(timed) == len(toks):
            kept = []
            for w, t in zip(timed, toks):
                s, e = old.to_source(w["start"]), old.to_source(max(w["start"], w["end"] - 1e-3))
                if new.kept(s, e) >= 0.5:
                    kept.append((t, {**w, "start": new.to_edit(s), "end": new.until(s, e)}))
            if not kept:
                continue
            moved.update(translated_text=" ".join(t for t, _ in kept), words=[w for _, w in kept])
        else:
            if new.kept(a, b) < 0.3:
                continue
            moved["words"] = []
        moved["start"], moved["end"] = new.to_edit(a), new.until(a, b)
        apart = [i for i in range(1, len(moved["words"])) if not -0.05 <= moved["words"][i]["start"] - moved["words"][i - 1]["end"] <= 1.5 + max(0.0, timed[i]["start"] - timed[i - 1]["end"])]
        if apart:  # its words are in different places now: each place gets its own card
            said = moved["translated_text"].split()
            for i, j in zip([0, *apart], [*apart, len(said)]):
                part = moved["words"][i:j]
                out.append({**moved, "translated_text": " ".join(said[i:j]), "words": part, "start": part[0]["start"], "end": max(part[-1]["end"], part[0]["start"] + 0.05)})
            continue
        if moved["words"]:
            moved["start"] = min(moved["start"], moved["words"][0]["start"]) if len(moved["words"]) == len(timed) else moved["words"][0]["start"]
            moved["end"] = max(moved["words"][-1]["end"], moved["end"] if len(moved["words"]) == len(timed) else 0)
        if moved["end"] - moved["start"] < 0.04:
            continue
        out.append(moved)
    return out
