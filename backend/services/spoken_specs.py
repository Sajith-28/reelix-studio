"""
REELIX — "தேர்ட்டி டூ ஜிபி ரேம்" → "32 GB RAM".

Sarvam writes English numbers the way they sound, in Tamil letters. Titles, spec checks and the blooper hunt need "32 GB", as Gemini
writes it. Only numbers in front of a unit (GB, TB, core, inch) and Apple's M1…M5 are rewritten; every other word stays as spoken.
"""

import re


def _key(text):
    """One spelling for the many ways of writing the same sound."""
    t = re.sub(r"[^\u0B80-\u0BFF]", "", text or "").replace("ஃ", "").replace("ண்ட", "ன்ட").replace("ட்ட", "ட")
    return t.replace("டுவெ", "ட்வெ").replace("தேர்", "தர்").replace("எயி", "எய்")


def _table(rows):
    return {_key(w): n for n, words in rows.items() for w in words.split()}


ONES = _table({1: "ஒன்", 2: "டூ டு", 3: "த்ரீ திரீ த்ரி", 4: "ஃபோர் போர்", 5: "ஃபைவ்", 6: "சிக்ஸ்", 7: "செவன்", 8: "எய்ட் ஏட்", 9: "நைன்"})
TEENS = _table({10: "டென்", 11: "லெவன் இலெவன் எலெவன்", 12: "ட்வெல்வ் ட்வெல்", 13: "தேர்ட்டீன்", 14: "ஃபோர்ட்டீன் ஃபோர்டீன்", 15: "ஃபிஃப்டீன்", 16: "சிக்ஸ்டீன்",
                17: "செவன்டீன்", 18: "எய்ட்டீன்", 19: "நைன்டீன்"})
TENS = _table({20: "ட்வென்டி ட்வென்ட்டி", 30: "தேர்ட்டி", 40: "ஃபார்ட்டி ஃபோர்ட்டி", 50: "ஃபிஃப்டி", 60: "சிக்ஸ்டி", 70: "செவன்டி", 80: "எய்ட்டி", 90: "நைன்டி நைன்ட்டி"})
HUNDRED = {_key(w) for w in ("ஹண்ட்ரட்", "ஹன்ட்ரட்", "ஹண்ட்ரெட்", "ஹன்ட்ரெட்")}
UNITS = {_key(w): u for u, words in {"GB": "ஜிபி", "TB": "டிபி", "core": "கோர்", "inch": "இன்ச் இஞ்ச்"}.items() for w in words.split()}
CHIP = re.compile(r"(சிபி|ஜிபி)[யு]+[ூு]?(.*)")
SPOKEN_HUNDREDS = {128, 192, 256, 512}  # "two fifty six": sizes that are sold; anything else is a number said twice


def _value(keys):
    """The number a run of words stands for, or None when they do not form one."""
    if not keys:
        return None
    if len(keys) >= 2 and keys[0] in ONES:
        said = keys[1] in HUNDRED
        rest = keys[2:] if said else keys[1:]
        tail = _value(rest) if rest else 0
        if tail is not None and tail < 100 and (said or tail >= 10):
            n = ONES[keys[0]] * 100 + tail
            return n if said or n in SPOKEN_HUNDREDS else None
        return None
    if len(keys) == 1:
        return next((t[keys[0]] for t in (ONES, TEENS, TENS) if keys[0] in t), None)
    if len(keys) == 2 and keys[0] in TENS and keys[1] in ONES:
        return TENS[keys[0]] + ONES[keys[1]]
    return None


def _end(text):
    return re.search(r"[.,?!।]*$", text).group(0)


def write_specs(words):
    """The same words with specs in digits. A number of several words becomes one, from the first sound to the last."""
    keys, out, i = [_key(w["text"]) for w in words], [], 0
    chip = [CHIP.fullmatch(re.sub(r"[.,?!।]+$", "", w["text"])) for w in words]

    def unit(j):
        if j >= len(words):
            return None
        if keys[j] == "கோ" and j + 1 < len(words) and chip[j + 1]:  # a swallowed "core"
            return "core"
        return UNITS.get(keys[j])
    while i < len(words):
        w = words[i]
        if keys[i] == "எம்" and i + 1 < len(words) and ONES.get(keys[i + 1], 9) <= 5 and not unit(i + 2):
            out.append({**w, "text": f"M{ONES[keys[i + 1]]}{_end(words[i + 1]['text'])}", "end": words[i + 1]["end"]})
            i += 2
            continue
        # The longest number that starts here and runs right up to a unit; a word that only looks like one stays.
        for n in range(4, 0, -1):
            value = _value(keys[i:i + n]) if i + n <= len(words) and unit(i + n) else None
            if value is not None:
                u = words[i + n]
                out.append({**w, "text": str(value), "end": words[i + n - 1]["end"]})
                out.append({**u, "text": unit(i + n) + _end(u["text"])})
                i += n + 1
                if i < len(words) and unit(i - 1) in ("GB", "TB") and keys[i] == _key("ரேம்"):
                    out.append({**words[i], "text": "RAM" + _end(words[i]["text"])})
                    i += 1
                elif i < len(words) and unit(i - 1) == "core" and chip[i]:
                    out.append({**words[i], "text": {"சிபி": "CPU", "ஜிபி": "GPU"}[chip[i].group(1)] + chip[i].group(2) + _end(words[i]["text"])})
                    i += 1
                break
        else:
            out.append(w)
            i += 1
    return out
