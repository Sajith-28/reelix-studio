"""
REELIX — Tamil script → Tanglish, offline

The AI pass writes the captions; this guarantees that whatever it skips (or if it is
unavailable) still comes out in Roman letters the way people type Tamil on Instagram.
Order: the project's tamil_dict.json spellings, then letter rules that voice stops by
position (க → k at the start of a word, g between vowels, kk doubled, nga after ங்).
"""

import json
import os
import re
from functools import lru_cache

VOWELS = {"அ": "a", "ஆ": "aa", "இ": "i", "ஈ": "ee", "உ": "u", "ஊ": "oo", "எ": "e", "ஏ": "e", "ஐ": "ai",
          "ஒ": "o", "ஓ": "o", "ஔ": "au"}
SIGNS = {"ா": "aa", "ி": "i", "ீ": "ee", "ு": "u", "ூ": "oo", "ெ": "e", "ே": "e", "ை": "ai",
         "ொ": "o", "ோ": "o", "ௌ": "au"}
PULLI = "்"
PLAIN = {"ங": "ng", "ஞ": "nj", "ண": "n", "ந": "n", "ன": "n", "ம": "m", "ய": "y", "ர": "r", "ல": "l", "வ": "v",
         "ழ": "zh", "ள": "l", "ற": "r", "ஜ": "j", "ஷ": "sh", "ஸ": "s", "ஹ": "h", "ஶ": "sh"}
# stop: (word-initial, between vowels, doubled / after another stop, after its nasal)
STOPS = {"க": ("k", "g", "k", "g"), "ச": ("s", "s", "ch", "j"), "ட": ("t", "d", "t", "d"),
         "த": ("th", "dh", "th", "dh"), "ப": ("p", "b", "p", "b")}
NASALS = set("ஙஞணநனம")
TAMIL = re.compile(r"[\u0B80-\u0BFF]+")


def has_tamil(text) -> bool:
    return bool(TAMIL.search(text or ""))


@lru_cache(maxsize=1)
def dictionary() -> dict:
    path = os.path.join(os.path.dirname(__file__), "..", "tamil_dict.json")
    try:
        with open(path, encoding="utf-8") as f:
            return {k: v for k, v in json.load(f).items() if isinstance(v, str)}
    except (OSError, ValueError):
        return {}


def _letters(word):
    """[(letter, vowel or '')] — a consonant without a sign carries the inherent 'a'."""
    word = word.replace("ொ", "ொ").replace("ோ", "ோ").replace("ௌ", "ௌ")
    out, i = [], 0
    while i < len(word):
        ch = word[i]
        nxt = word[i + 1] if i + 1 < len(word) else ""
        if ch in VOWELS:
            out.append(("", VOWELS[ch]))
        elif ch in STOPS or ch in PLAIN:
            if nxt == PULLI:
                out.append((ch, ""))
                i += 1
            elif nxt in SIGNS:
                out.append((ch, SIGNS[nxt]))
                i += 1
            else:
                out.append((ch, "a"))
        elif ch == "ஃ":
            out.append(("ஃ", ""))
        i += 1
    return out


def romanize_run(word: str) -> str:
    letters = _letters(word)
    out = []
    for i, (c, v) in enumerate(letters):
        prev, prev_v = letters[i - 1] if i else ("", "")
        nxt = letters[i + 1][0] if i + 1 < len(letters) else ""
        closed_prev = i > 0 and prev_v == "" and prev != ""  # previous consonant carries a pulli
        if c == "ஃ":
            continue
        if prev == "ஃ" and c in "பஜ":
            out.append({"ப": "f", "ஜ": "z"}[c] + v)
            continue
        if c in STOPS:
            first, between, double, nasal = STOPS[c]
            if v == "" and nxt == c:            # first half of a doubled stop
                s = {"ச": "", "த": ""}.get(c, double)
            elif closed_prev and prev == c:
                s = double
            elif closed_prev and prev in NASALS:
                s = nasal
            elif i == 0:
                s = first
            elif closed_prev and prev in STOPS or v == "" and nxt in STOPS:
                s = double
            else:
                s = between
        elif c == "ற":
            if v == "" and nxt == "ற":           # ற்ற → tr
                s = "t"
            elif closed_prev and prev == "ன":    # ன்ற → ndr
                s = "dr"
            else:
                s = "r"
        elif c == "ங" and v == "" and nxt == "க":
            s = "n"                               # ங்க → n + g(a)
        elif c == "ஞ" and v == "" and nxt == "ச":
            s = "n"                               # ஞ்ச → n + j(a)
        else:
            s = PLAIN.get(c, "")
        if v == "aa" and i == len(letters) - 1 and i > 0:
            v = "a"  # nanba, irukka: nobody types the long vowel at the end
        out.append(s + v)
    return "".join(out)


def romanize(text: str) -> str:
    """Any mix of Tamil and Latin text → Latin only; punctuation and English are untouched."""
    d = dictionary()
    return TAMIL.sub(lambda m: d.get(m.group(0)) or romanize_run(m.group(0)), text or "")


# ───────────── are these the right spellings? ─────────────

def skeleton(text) -> str:
    """The consonants one hears, so that ஸ்டோருக்கு and "store-ku", or பிரைஸ் and "price", can be compared."""
    t = re.sub(r"[^a-z]", "", (romanize(text) if has_tamil(text) else text or "").lower())
    t = re.sub(r"c(?=[eiy])", "s", t)
    for a, b in (("tion", "shn"), ("ph", "f"), ("gh", "g"), ("th", "t"), ("dh", "t"), ("sh", "s"), ("ch", "s"), ("zh", "l"), ("ck", "k"), ("wh", "v"), ("qu", "kv"), ("x", "ks"), ("kn", "n")):
        t = t.replace(a, b)
    t = t.translate(str.maketrans("bdgczqvwjf", "ptkssk" + "vvsp"))
    return re.sub(r"(.)\1+", r"\1", t[:1] + re.sub(r"[aeiouyh]", "", t[1:]) if t[:1] in "aeiou" else re.sub(r"[aeiouyh]", "", t))


def alike(word, spelling) -> float:
    """0…1: how much a spelling sounds like the word."""
    from difflib import SequenceMatcher
    a, b = skeleton(word), skeleton(spelling)
    a, b = (a.lstrip("aeiou") or a, b.lstrip("aeiou") or b)
    if not a or not b:
        return 0.5 if a == b else 0.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def in_step(words, say):
    """
    ({number: spelling} with every spelling at the word it belongs to, {number the AI used: right number}).
    `words` = {number: spoken text}, `say` what the AI returned. It is asked for one spelling per number, but when it leaves out a word all the later ones move up by one; read
    together with the sounds of the words the list finds its place again. A spelling that fits nowhere is dropped.
    """
    left = sorted(words)
    right = [k for k in sorted(say) if say[k]]
    n, m = len(left), len(right)
    if not n or not m:
        return {}, {}
    skip, best = -0.28, [[0.0] * (m + 1) for _ in range(n + 1)]
    fit = [[alike(words[left[i]], say[right[j]]) if abs(left[i] - right[j]) <= 12 else -9.0 for j in range(m)] for i in range(n)]
    for i in range(n + 1):
        for j in range(m + 1):
            if i or j:
                best[i][j] = max(
                    best[i - 1][j - 1] + fit[i - 1][j - 1] - 0.4 + (0.12 if left[i - 1] == right[j - 1] else 0.0) if i and j else -1e9,
                    best[i - 1][j] + skip if i else -1e9, best[i][j - 1] + skip if j else -1e9)
    out, where, i, j = {}, {}, n, m
    while i and j:
        pair = best[i - 1][j - 1] + fit[i - 1][j - 1] - 0.4 + (0.12 if left[i - 1] == right[j - 1] else 0.0)
        if abs(best[i][j] - pair) < 1e-9:
            if fit[i - 1][j - 1] >= 0.3 or left[i - 1] == right[j - 1]:
                out[left[i - 1]], where[right[j - 1]] = say[right[j - 1]], left[i - 1]
            i, j = i - 1, j - 1
        elif abs(best[i][j] - best[i - 1][j] - skip) < 1e-9:
            i -= 1
        else:
            j -= 1
    # At its own number a spelling may sound different (LLM, abbreviations), but not when its neighbours had to move.
    moved = {k for k in out if say.get(k) != out[k]}
    return {k: v for k, v in out.items() if alike(words[k], v) >= 0.3 or not any(abs(k - x) <= 3 for x in moved)}, where
