"""
REELIX — Tamil script helpers

A deterministic Tamil → Tanglish transliterator. The LLM does the real work
(services/tanglish.py); this guarantees a readable Tanglish word whenever the
LLM is unavailable or skips one, so Tamil script can never leak into a Tanglish
caption. Grantha letters and voicing follow everyday chat spelling.
"""

import json
import os
import re
import unicodedata
from functools import lru_cache

VOWELS = {"அ": "a", "ஆ": "aa", "இ": "i", "ஈ": "ee", "உ": "u", "ஊ": "oo", "எ": "e", "ஏ": "e",
          "ஐ": "ai", "ஒ": "o", "ஓ": "o", "ஔ": "au"}
SIGNS = {"ா": "aa", "ி": "i", "ீ": "ee", "ு": "u", "ூ": "oo", "ெ": "e", "ே": "e",
         "ை": "ai", "ொ": "o", "ோ": "o", "ௌ": "au"}
CONSONANTS = {"க": "k", "ங": "ng", "ச": "s", "ஞ": "nj", "ட": "t", "ண": "n", "த": "th", "ந": "n",
              "ப": "p", "ம": "m", "ய": "y", "ர": "r", "ல": "l", "வ": "v", "ழ": "zh", "ள": "l",
              "ற": "r", "ன": "n", "ஜ": "j", "ஷ": "sh", "ஸ": "s", "ஹ": "h", "ஶ": "sh"}
PULLI = "்"
SOFT = {"க": "g", "ச": "s", "ட": "d", "த": "dh", "ப": "b"}      # between vowels
NASAL = {"க": "g", "ச": "j", "ட": "d", "த": "dh", "ப": "b", "ற": "r"}  # after a nasal
NASALS = "ஙஞணநமன"

TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")


def has_tamil(text: str) -> bool:
    return bool(TAMIL_RE.search(text or ""))


def clean_token(text: str) -> str:
    """Letters, digits and combining marks only, casefolded — the form words are compared in."""
    return "".join(c for c in unicodedata.normalize("NFC", text or "")
                   if unicodedata.category(c)[0] in "LNM").casefold()


@lru_cache(maxsize=1)
def dictionary() -> dict:
    """Hand-made spellings from tamil_dict.json (Tamil word → Tanglish)."""
    path = os.path.join(os.path.dirname(__file__), "..", "tamil_dict.json")
    with open(path, encoding="utf-8") as fh:
        return {unicodedata.normalize("NFC", k): v for k, v in json.load(fh).items() if isinstance(v, str)}


def _syllables(word: str) -> list:
    """[(consonant or '', vowel sound or '', independent)]"""
    out, i = [], 0
    while i < len(word):
        ch = word[i]
        nxt = word[i + 1] if i + 1 < len(word) else ""
        if ch in CONSONANTS:
            if nxt == PULLI:
                out.append((ch, ""))
                i += 2
            elif nxt in SIGNS:
                out.append((ch, SIGNS[nxt]))
                i += 2
            else:
                out.append((ch, "a"))
                i += 1
        elif ch in VOWELS:
            out.append(("", VOWELS[ch]))
            i += 1
        else:
            out.append((None, ch if ch != "ஃ" else ""))
            i += 1
    return out


def _romanize_run(word: str) -> str:
    if word in dictionary():
        return dictionary()[word]
    word = word.replace("ஃப", "\ue000")  # ஃப is how Tamil writes "f"
    syl = _syllables(word)
    out = ""
    for i, (con, vowel) in enumerate(syl):
        if con is None:
            out += "f" if vowel == "\ue000" else (SIGNS.get(vowel) or ("" if vowel == PULLI else vowel))
            if vowel == "\ue000" and not (i + 1 < len(syl) and syl[i + 1][0] is None):
                out += "a"
            continue
        prev = syl[i - 1] if i else None
        nxt = syl[i + 1] if i + 1 < len(syl) else None
        sound = CONSONANTS.get(con, "")
        doubled = bool(prev and prev[1] == "" and prev[0] == con)
        if con == "ச" and (doubled or (nxt and not vowel and nxt[0] == "ச")):
            sound = "ch" if vowel else "c"
        elif con == "த" and not vowel and nxt and nxt[0] == "த":
            sound = "t"
        elif con == "ற" and (doubled or (nxt and not vowel and nxt[0] == "ற")):
            sound = "t" if not vowel else "r"
        elif prev and prev[1] == "" and prev[0] and prev[0] in NASALS and con in NASAL:
            sound = NASAL[con]
        elif prev and prev[1] and vowel and con in SOFT:
            sound = SOFT[con]
        if con == "ங" and not vowel and nxt and nxt[0] == "க":
            sound = "n"
        if con == "ஞ" and not vowel and nxt and nxt[0] == "ச":
            sound = "n"
        out += sound + vowel
    # Chat spelling shortens a final long vowel: "naama" not "naamaa".
    return re.sub(r"aa$", "a", out) if len(out) > 4 else out


def romanize(text: str) -> str:
    """Transliterates every Tamil run in `text`; Latin text and punctuation pass through."""
    text = unicodedata.normalize("NFC", text or "")
    return re.sub(r"[\u0B80-\u0BFF]+", lambda m: _romanize_run(m.group(0)), text)
