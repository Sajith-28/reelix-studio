"""
REELIX — client titles: decides WHERE a client's video carries text or pictures, the way their editor does it.

Ameen's videos are not subtitled. Only these moments get something on screen, and in between the frame stays clean:
greeting and opener, the topic or budget, the model, its specifications, one or two strong benefits, clips that
illustrate a point, the follow button and the goodbye. Everything that follows a pattern is found by rules, so it
works without AI; the AI adds the topic, the benefits and picture ideas.

Elements point at words (w0..w1), not at seconds, so they stay in place when the cut changes.
"""

import re

from services import clients, pictures, stop
from services.captions import display_word
from services.llm import ask_json
from services.tanglish import romanize

HOLD = 0.35
FRONT = {"pair", "price", "accent", "model", "specs", "best", "bye"}

_ALIASES = {"kor": "core", "koar": "core", "koor": "core", "rem": "ram", "raem": "ram", "raam": "ram", "gibi": "gb", "jibi": "gb", "tibi": "tb",
            "em": "m", "yem": "m", "on": "1", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "eyar": "air", "er": "air", "aer": "air",
            "maks": "max", "meks": "max", "mex": "max", "pro": "pro", "ultra": "ultra", "siries": "series", "seeris": "series", "series-la": "series",
            "hai": "hi", "haai": "hi", "haay": "hi", "hello": "hi", "frends": "friends", "prends": "friends", "pirends": "friends", "friend": "friends",
            "peththar": "better", "bettara": "better", "pettar": "better", "best-aa": "best", "pest": "best", "beast": "best", "pettari": "battery",
            "bekkap": "backup", "back-up": "backup", "leptap": "laptop", "lapdap": "laptop", "paalo": "follow", "folo": "follow", "taattaa": "tata",
            "daadaa": "tata", "taata": "tata", "dada": "tata", "ta-ta": "tata", "inkrees": "increase", "inkris": "increase", "patjet": "budget",
            "tu": "to", "too": "to", "doo": "to", "du": "to", "sipiyu": "cpu", "jipiyu": "gpu", "storej": "storage", "velkam": "welcome", "visit": "visit"}


# Tamil spellings the recognisers use for English shop words (endings are cut off before the lookup).
_TAMIL = {
    "hi": "ஹாய் ஹலோ", "friends": "பிரண்ட்ஸ் ப்ரெண்ட்ஸ் பிரெண்ட்ஸ் ஃபிரண்ட்ஸ் ஃப்ரெண்ட்ஸ்", "namma": "நம்ம", "store": "ஸ்டோர் ஸ்டோர்ல ஷாப்ல ஷாப்", "paatheenganna": "பாத்தீங்கன்னா பார்த்தீங்கன்னா",
    "k": "கே", "to": "டு டூ", "budget": "பட்ஜெட் பட்ஜெட்ல", "increase": "இன்க்ரீஸ் இன்கிரீஸ்", "m": "எம்", "series": "சீரிஸ் சீரிஸ்ல சீரிஸ", "1": "ஒன்", "3": "த்ரீ", "4": "ஃபோர் ஃபோர்", "5": "ஃபைவ்",
    "air": "ஏர்", "pro": "ப்ரோ ப்ரோ", "max": "மேக்ஸ் மேக்ஸ", "ultra": "அல்ட்ரா", "gb": "ஜிபி", "tb": "டிபி", "ram": "ரேம் ராம்", "ssd": "எஸ்எஸ்டி", "storage": "ஸ்டோரேஜ்", "core": "கோர்",
    "cpu": "சிபியு", "gpu": "ஜிபியு", "better": "பெட்டர் பெட்டரா", "best": "பெஸ்ட் பெஸ்ட்டா", "battery": "பேட்டரி", "backup": "பேக்கப்", "laptop": "லேப்டாப் லேப்டாப்னு", "mac": "மேக்",
    "macbook": "மேக்புக்", "production": "ப்ரொடக்ஷன் ப்ரொடக்ஷன்க்காண்டி புரொடக்ஷன் ப்ரொடக்‌ஷன்", "editing": "எடிட்டிங்", "sound": "சவுண்ட்", "music": "மியூசிக்",
    "video": "வீடியோ", "photo": "போட்டோ ஃபோட்டோ", "gaming": "கேமிங்", "coding": "கோடிங்", "multitasking": "மல்டி மல்டிடாஸ்கிங்", "follow": "ஃபாலோ பாலோ", "tata": "டாட்டா டாடா", "welcome": "வெல்கம்", "visit": "விசிட்"}
_BY_TAMIL = {w: en for en, ws in _TAMIL.items() for w in ws.split()}


# What these machines are really sold with. Speech recognition drops digits ("32 GB" → "2 GB"); a wrong spec must not go on screen.
_REAL = {"RAM": ["4GB", "8GB", "16GB", "18GB", "24GB", "32GB", "36GB", "48GB", "64GB", "96GB", "128GB"],
         "SSD": ["128GB", "256GB", "512GB", "1TB", "2TB", "4TB", "8TB"], "CPU": ["4", "6", "8", "10", "11", "12", "14", "16", "20", "24"],
         "GPU": ["7", "8", "10", "14", "16", "18", "19", "20", "24", "30", "32", "38", "40", "48", "60", "64", "76"]}


def check_spec(number, unit, what):
    """(label, sure). An impossible size is corrected when only one real one ends the same way, else marked to check."""
    size = f"{number}{unit}"
    label = f"{size} {what}" if unit else f"{number} Core {what}"
    if size in _REAL[what]:
        return label, True
    fits = [r for r in _REAL[what] if r.endswith(size)]
    if what == "RAM" and size == "2GB":
        fits = ["32GB"]
    if len(fits) == 1:
        return (f"{fits[0]} {what}" if unit else f"{fits[0]} Core {what}"), False
    return label, False


def _tokens(words, target):
    """[(clean lower-case token, word index)] of the words that are spoken as text."""
    out = []
    for i, w in enumerate(words):
        if w.get("sound") or w.get("half"):
            continue
        known = _BY_TAMIL.get(re.sub(r"[.,?!]", "", w["text"]).strip())
        if known:
            out.append((known, i))
            continue
        for part in re.findall(r"[a-z]+-[a-z]+|\d+|(?:gb|tb)(?=ram|ssd)|[a-z]+", re.sub(r"(\d)([a-z])", r"\1 \2", re.sub(r"([a-z])(\d)", r"\1 \2", display_word(w, "Tanglish").lower()))):
            head = re.sub(r"-(la|le|ku|kku|nu|nga|ngo|um|aa|a|ah|laam|kaandi|oda|la-um)$", "", part)
            for suffix in ("ngka", "nga"):
                if head.endswith(suffix) and head[: -len(suffix)] in ("ssd", "gpu", "cpu", "ram"):
                    head = head[: -len(suffix)]
            out.append((_ALIASES.get(part) or _ALIASES.get(head) or head, i))
    return out


# ── "Ippo namma store-ku paatheenganna Kaushik bro vandhirukkaaru": shown as it is said, up to the customer's arrival ──
_STORE = re.compile(r"(?:i?s?h?u?[td][oau]+r|sooru|shop|shaap|kada[iy]|sho+w?r+oo?m)[a-z]*?(k+u|l[ae])?$")
_LOOK = re.compile(r"pa+r?[th]+[ie]+n*(?:n|ng|k)")
_LEAD = re.compile(r"ip+[ao]|in+[ai]+k+[iu]|indru|today")
_CAME = re.compile(r"van+[dt]h?[aiu]*r+u+k+(\w*)|van+[dt]h?a+([rn]\w*)")
_POLITE = re.compile(r"(?:[bp]u?ro+|an+a+|ak+a+|sir|saar|mada+m|ma+m|ji|brother|sister|family|customer)$")
_LINE = 17  # letters that stay large on one line


def _heard(w):
    return re.sub(r"[^a-z]", "", (_BY_TAMIL.get(re.sub(r"[.,?!]", "", w["text"]).strip()) or display_word(w, "Tanglish")).lower())


def _came(said, following=""):
    """(words used, spelling on screen) when somebody "came": vandhirukkaaru, vandhaanga, or "vandhu irukkaaru" as two words."""
    m, used = _CAME.match(said), 1
    if not m and re.fullmatch(r"van+[dt]h?u", said) and re.match(r"iru+k+", following):
        m, used = _CAME.match("vandh" + following), 2
    if not m:
        return 0, ""
    end = m.group(1) if m.group(1) is not None else m.group(2)
    who = "anga" if "ng" in end else "om" if "om" in end else "aru"
    return used, f"Vandhu Iruk{who}" if m.group(1) is not None else f"Vandh{who}"


def opener(words, first):
    """
    Titles for the opening sentence, from the word "namma" on, or [] when no shop is named. Only words that are really said are
    shown, two lines at a time, each while it is spoken; it ends with the customer's name and arrival when there is one.
    """
    said = [_heard(w) for w in words]
    n = len(words)

    def runs_on(j):
        """Word j still belongs to the sentence of the word before it."""
        return j < n and words[j]["start"] - words[j - 1]["end"] < 1.2 and not re.search(r"\d", words[j]["text"]) and said[j] != "hi"
    shop = next((j for j in range(first + 1, min(n, first + 3)) if _STORE.match(said[j])), None)
    if shop is None:
        return visitor(words, first)
    lines = []  # (text, first word, last word)
    lead = first
    while lead and first - lead < 2 and _LEAD.match(said[lead - 1]) and words[lead]["start"] - words[lead - 1]["end"] < 0.8:
        lead -= 1
    raw = re.sub(r"[.,?!]", "", words[shop]["text"]).strip()
    tail = "ku" if raw.endswith("கு") else "la" if raw.endswith(("ல", "லே", "லை")) else _STORE.match(said[shop]).group(1) or ""
    store = ("Showroom" if "room" in said[shop] or "rum" in said[shop] else "Kadai" if said[shop].startswith("kada") else "Shop" if "sho" in said[shop] or "sha" in said[shop] else "Store") + (" Ku" if "k" in tail else " La" if tail else "")
    if lead < first:
        lines += [(" ".join([*("Ippo" if said[j].startswith("ip") else "Innaiku" if said[j].startswith("in") and "k" in said[j] else said[j].title() for j in range(lead, first)), "Namma"]), lead, first),
                  (store, first + 1, shop)]
    else:
        lines.append((f"Namma {store}", first, shop))
    at = shop + 1
    look = next((j for j in range(at, min(n, at + 2)) if runs_on(j) and _LOOK.match(said[j])), None)
    if look is not None:
        lines.append(("Pathingana", look, look))
        at = look + 1
    # Who came? A name with "bro", "anna"..., or whoever stands before "vandhirukkaaru".
    j, polite, came = at, None, 0
    while runs_on(j) and j < at + 9:
        came, text = _came(said[j], said[j + 1] if j + 1 < n else "")
        if came or (polite is not None and j > polite + 1):
            break
        if _POLITE.match(said[j]):
            polite = j
        if re.search(r"[.?!]$", words[j]["text"]) and polite is None:
            break
        j += 1
    last = j - 1 if came else polite
    if last is not None and last >= at:
        row = []
        for k in range(at, last + 1):
            if words[k].get("sound") or words[k].get("half"):
                continue
            shown = "Bro" if re.fullmatch(r"[bp]u?ro+", said[k]) and k > at else re.sub(r"[.,?!]", "", display_word(words[k], "Tanglish")).strip().title()
            if row and len(f"{row[0]} {shown}") <= _LINE:
                row = [f"{row[0]} {shown}", row[1], k]
            else:
                lines += [tuple(row)] if row else []
                row = [shown, k, k]
        lines += [tuple(row)] if row else []
    if came:
        lines.append((text, j, j + came - 1))
    return [{"type": "pair", "w0": a[1], "w1": (b or a)[2], "top": a[0], "bottom": b[0] if b else ""}
            for a, b in ((lines[k], lines[k + 1] if k + 1 < len(lines) else None) for k in range(0, len(lines), 2))]


def visitor(words, first):
    """[title] for a customer who is introduced without naming the shop: "Gautham bro vandhirukkaaru", said within a few words of `first`."""
    said, n = [_heard(w) for w in words], len(words)
    for j in range(first, min(n, first + 9)):
        came, text = _came(said[j], said[j + 1] if j + 1 < n else "")
        polite = j if _POLITE.match(said[j]) and j > first else None
        if not came and polite is None:
            if re.search(r"[.?!]$", words[j]["text"]) and j > first:
                break
            continue
        last = polite if polite is not None else j - 1
        name = [k for k in range(first, last + 1) if not words[k].get("sound") and not words[k].get("half") and not said[k].startswith(("nam", "ip", "in", "pat", "paa", "oru", "hi"))]
        own = [k for k in name if k != polite]
        if not own or len(own) > 2 or any(re.match(r"iru|laptop|mac|model|super|nal+a|romba", said[k]) for k in own):
            return []  # a sentence that only ends with "bro" introduces nobody
        shown = " ".join("Bro" if re.fullmatch(r"[bp]u?ro+", said[k]) else re.sub(r"[.,?!]", "", display_word(words[k], "Tanglish")).strip().title() for k in name)
        if polite is not None:
            came, text = _came(said[j + 1], said[j + 2] if j + 2 < n else "") if j + 1 < n else (0, "")
            return [{"type": "pair", "w0": name[0], "w1": j + came, "top": shown if came else "", "bottom": text or shown}]
        return [{"type": "pair", "w0": name[0], "w1": j + came - 1, "top": shown, "bottom": text}]
    return []


def missing_titles(p, tmap):
    """The plan with the fixed titles (opening, name, model, specs) it lacks; what is there already stays untouched."""
    words, plan = p["words"], list(p["plan"])
    order = [i for i, w in enumerate(words) if tmap.kept(w["start"], w["end"]) >= 0.5]
    gold = (p.get("options") or {}).get("spec_style") != "lime"
    for e in rule_elements([words[i] for i in order]):
        e = {**e, "w0": order[e["w0"]], "w1": order[e["w1"]], **({"lines": [{**x, "w": order[x["w"]]} for x in e["lines"]]} if "lines" in e else {})}
        if e["type"] not in ("pair", "model", "specs") or any(_overlaps(e, o) for o in plan if o["type"] in FRONT):
            continue
        if e["type"] == "model":
            e["behind"] = gold
        plan.append({**e, "id": f"m{len(plan) + 1}", "enabled": True})
    return sorted(plan, key=lambda e: e["w0"])


def rule_elements(words, target="Tanglish"):
    """Everything in this client's style that follows a fixed pattern."""
    toks = _tokens(words, target)
    text = [t for t, _ in toks]
    n, found = len(text), []

    def add(kind, a, b, **kw):
        found.append({"type": kind, "w0": toks[a][1], "w1": toks[min(b, n - 1)][1], **kw})

    def at(i, *options):
        return i < n and text[i] in options

    greeted = opened = False
    specs = []
    i = 0
    while i < n:
        t = text[i]
        if not greeted and t == "hi" and at(i + 1, "friends"):
            add("pair", i, i + 1, top="Hello" if re.match(r"h[ae]l", romanize(display_word(words[toks[i][1]], target)).lower()) else "Hi", bottom="Friends", thin=True)
            greeted = True
        elif greeted and not opened and not t.startswith("namm") and toks[i][1] > found[-1]["w1"] and toks[i][1] - found[-1]["w1"] <= 1 and not any(
                x.startswith("namm") for x, _ in toks[i:i + 4]) and visitor(words, toks[i][1]):
            found += visitor(words, toks[i][1])
            opened = True
            while i + 1 < n and toks[i + 1][1] <= found[-1]["w1"]:
                i += 1
        elif not opened and t.startswith("namm") and opener(words, toks[i][1]):
            found += opener(words, toks[i][1])
            opened = True
            while i + 1 < n and toks[i + 1][1] <= found[-1]["w1"]:
                i += 1
        elif t.isdigit() and at(i + 1, "k"):
            j = i + 2
            if at(j, "to", "-") or (j < n and text[j].isdigit()):
                k = j + 1 if text[j] in ("to", "-") else j
                if k < n and text[k].isdigit():
                    last = k + 1 if at(k + 1, "k") else k
                    end = last + 1 if last + 1 < n and text[last + 1].startswith("budget") else last
                    add("pair", i, end, top=f"{t}k - {text[k]}k", bottom="Budget", red=True, rise=True, money=True)
                    i = end + 1
                    continue
            if j < n and text[j].startswith("incr"):
                add("price", i, j, top=f"{t}K", bottom="Increase", behind=True)
                i = j
        elif t == "m" and at(i + 1, "series"):
            add("accent", i, i + 1, bottom="M Series")
        elif t == "m" and i + 1 < n and text[i + 1] in [*"123456789", "to"]:
            end, name = i + 1, f"M{'2' if text[i + 1] == 'to' else text[i + 1]}"
            if at(i + 2, "air", "pro", "max", "ultra"):
                end, name = i + 2, f"{name} {text[i + 2].title()}"
            if not any(e["type"] == "model" and e["text"] == name for e in found):
                add("model", i, end, text=name, behind=True)
            i = end
        elif t.isdigit() and at(i + 1, "gb", "tb") and at(i + 2, "ram", "ssd", "storage", "memory", "unified"):
            what = "RAM" if text[i + 2] in ("ram", "memory", "unified") else "SSD"
            specs.append((i, i + 2, *check_spec(t, text[i + 1].upper(), what)))
            i += 2
        elif t.isdigit() and at(i + 1, "core") and at(i + 2, "cpu", "gpu"):
            specs.append((i, i + 2, *check_spec(t, "", text[i + 2].upper())))
            i += 2
        elif t == "battery" and at(i + 1, "backup"):
            start = i - 1 if i and text[i - 1] in ("better", "best", "good", "super") else i
            if not any((e.get("bottom") or "").endswith("Backup") for e in found):
                add("pair", start, i + 1, **({"top": text[start].title(), "bottom": "Battery Backup"} if start < i else {"top": "Battery", "bottom": "Backup"}), thin=True)
        elif t == "best" and at(i + 1, "laptop") and not any(e["type"] == "best" for e in found):
            add("best", i, i + 1, top="Best", bottom="Laptop")
        elif t == "follow":
            add("follow", max(0, i - 3), n - 1)
        elif t == "tata":
            add("bye", i, i, text="Tata")
        i += 1

    group = []
    said = set()
    for a, b, label, sure in specs:
        if label in said:  # repeated later in the talk: one mention on screen is enough
            continue
        said.add(label)
        if group and words[toks[a][1]]["start"] - words[toks[group[-1][1]][1]]["end"] < 1.2 and len(group) < 3 \
                and ("Core" in label) == ("Core" in group[-1][2]):
            group.append((a, b, label, sure))
        else:
            if group:
                found.append(_specs(group, toks))
            group = [(a, b, label, sure)]
    if group:
        found.append(_specs(group, toks))
    if any(e["type"] == "follow" for e in found):
        for e in found:
            if e["type"] == "bye":
                e["enabled"] = False  # the follow button is already on screen at that moment
    return sorted(found, key=lambda e: e["w0"])


def _specs(group, toks):
    return {"type": "specs", "w0": toks[group[0][0]][1], "w1": toks[group[-1][1]][1],
            "lines": [{"text": label, "w": toks[a][1]} for a, _, label, _ in group], **({} if all(g[3] for g in group) else {"check": True})}


def _prompt(words, fixed, tags):
    lines = "\n".join(f"{i}\t{w['start']:.1f}\t{display_word(w, 'Tanglish')}" for i, w in enumerate(words) if not w.get("sound"))
    taken = ", ".join(f"{e['w0']}-{e['w1']}" for e in fixed)
    return (
        "You plan the on-screen titles for a laptop shop's Instagram Reels (Ameen Macs, Chennai). The style is NOT subtitles: most of the talk has "
        "nothing on screen. Greeting, prices, model name, RAM/SSD/CPU specs, follow and goodbye are already handled (word ranges " + (taken or "none") +
        "). You only add:\n"
        '1) "titles": 1 to 3 two-line titles. FIRST the hook, right after the opener in the first 6 seconds: what customers asked for. Then at most '
        "two strong benefits later. top = 1-2 short words in English or Tanglish, bottom = 1-2 words, each line at most 16 characters. Real examples: "
        '{"top": "Last", "bottom": "Few Days-ahveh"}, {"top": "DJ", "bottom": "Production"}, {"top": "Better", "bottom": "Battery Backup"}. Use words '
        "that are really spoken, at the word range where they are spoken. No title for filler sentences.\n"
        '2) "pictures": 0 to 3 moments that deserve a picture behind the speaker. First understand what the sentence MEANS, then choose. Only two reasons '
        'count. "role": the talk names what the laptop is for (video editing, music production, developer, student...): show a person doing exactly that '
        'job. "feeling": the words carry a clear emotion or action, for example "vandhaaru, paarthaaru, udhane purchase pannitaaru" = a delighted customer '
        "buying on the spot; show that emotion. If a sentence has neither, give no picture: a random picture is worse than none.\n"
        '"heard" = the 1 to 4 spoken words that prove it, copied from the list. "topic" = 1-3 words naming the role or feeling. "meaning" = one sentence for the '
        'person who picks the picture. "search" = 3-5 plain English words to find real footage of it. "scene" = one sentence describing the ideal picture: who, '
        "doing what, where, with which expression. Range = the whole phrase, 1.5 to 5 seconds.\n"
        f"Topics the client already has pictures for: {tags}\n"
        "Never overlap the handled ranges with a title, and never overlap two pictures.\n"
        'Return only JSON: {"titles": [{"from": 8, "to": 11, "top": "DJ", "bottom": "Production"}], "pictures": [{"from": 8, "to": 16, "reason": "role", '
        '"heard": "DJ production", "topic": "dj", "meaning": "Many customers ask for a laptop to work as a DJ", "search": "dj mixing music party", "scene": "a DJ with '
        'headphones playing at a party, hands on the mixer, coloured lights"}]}\n\nWords (index, second, word):\n' + lines)


def _sounds(text):
    """Consonant skeleton, so "Production" and "prodagshan", "Days" and "tess" can be compared."""
    t = re.sub(r"[^a-z]", "", text.lower())
    for a, b in (("ph", "f"), ("th", "t"), ("dh", "t"), ("sh", "s"), ("ch", "s"), ("zh", "l"), ("ck", "k"), ("x", "ks")):
        t = t.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouyhw]", "", t.translate(str.maketrans("bdgczqv", "ptkssk" + "v"))))


def _is_spoken(text, words, span):
    """Titles may only show what the speaker says at that moment: an invented word on screen is worse than none."""
    near = [w for w in words[max(0, span[0] - 2): span[1] + 3] if not w.get("sound")]
    heard = " ".join(_sounds(romanize(w["text"])) + " " + _sounds(display_word(w, "Tanglish")) for w in near)
    raw = " ".join(display_word(w, "Tanglish").lower() + " " + _BY_TAMIL.get(w["text"].strip(".,?!"), "") for w in near)
    for part in re.findall(r"[A-Za-z0-9]+", text):
        if len(part) <= 2 or part.lower() in raw:
            continue
        if not _sounds(part) or _sounds(part)[:3] not in heard:
            return False
    return True


def _plain(words, a, b):
    """What is said from word a to b, in Latin letters, for matching roles and feelings."""
    part = words[max(0, a): b + 1]
    return " ".join(f"{_BY_TAMIL.get(w['text'].strip('.,?!'), '')} {display_word(w, 'Tanglish')} {romanize(w['text'])}" for w in part if not w.get("sound")).lower()


def _role_is_spoken(topic, words, span):
    """A picture about a job needs that job in the sentence: "video editing" may not appear because the talk is about a laptop."""
    role = pictures.named_role(topic)
    return role is None or any(n == role for k, n, *_ in pictures.reasons(_plain(words, span[0] - 3, span[1] + 3)))


def meaning_clips(words):
    """Pictures found without AI: every role or feeling that is really named, held for its phrase."""
    out, seen = [], set()
    for i, w in enumerate(words):
        if w["start"] < 1.5 or w.get("sound"):
            continue
        for kind, name, *_ in pictures.reasons(_plain(words, i, min(len(words) - 1, i + 1))):
            if name in seen or (out and w["start"] - words[out[-1]["w0"]]["start"] < 1.0):
                continue
            seen.add(name)
            a, b = i, i + 1
            while a > 0 and words[i]["start"] - words[a - 1]["start"] < 0.7 and not re.search(r"[.?!]$", words[a - 1]["text"]):
                a -= 1
            while b + 1 < len(words) and words[b]["end"] - words[a]["start"] < 2.4 and not re.search(r"[.?!]$", words[b]["text"]):
                b += 1
            b = min(b, len(words) - 1)
            if out and a <= out[-1]["w1"]:
                a = min(i, out[-1]["w1"] + 1)
                out[-1]["w1"] = max(out[-1]["w0"], a - 1)
            search, scene = pictures.brief(name)
            out.append({"type": "media", "w0": a, "w1": max(a, b), "layout": "behind", "query": name, "search": search, "scene": scene,
                        "meaning": f"The speaker talks about {name}: {scene}"})
    return out


def _overlaps(a, b):
    return a["w0"] <= b["w1"] and b["w0"] <= a["w1"]


def ai_elements(words, fixed, pack, kept):
    """Topic, benefits and pictures from the AI, each one checked before it is allowed on screen."""
    index = clients.library(pack)
    tags = "; ".join(", ".join(v.get("tags", [])) for v in index.values()) or "none yet"
    spoken = [w for i, w in enumerate(words) if i in kept]
    back = [i for i in range(len(words)) if i in kept]
    place = {old: new for new, old in enumerate(back)}
    near = [{**e, "w0": place.get(e["w0"], 0), "w1": place.get(e["w1"], 0)} for e in fixed]
    reply, who = ask_json(_prompt(spoken, near, tags), None, 20.0, True)
    if reply is None:
        return [], f"The AI could not suggest titles and pictures just now ({who[:120]}). Add them yourself with + Add."
    out = []

    def span(x):
        try:
            a, b = int(x["from"]), int(x["to"])
        except (KeyError, TypeError, ValueError):
            return None
        return (back[a], back[b]) if 0 <= a <= b < len(back) and b - a < 40 else None

    for x in (reply.get("titles") or [])[:4]:
        r = span(x) if isinstance(x, dict) else None
        top, bottom = (str(x.get(k) or "").strip() for k in ("top", "bottom")) if r else ("", "")
        if not r or not bottom or len(top) > 18 or len(bottom) > 18 or not _is_spoken(f"{top} {bottom}", words, r):
            continue
        e = {"type": "pair" if top else "accent", "w0": r[0], "w1": r[1], "top": top, "bottom": bottom}
        if not any(_overlaps(e, o) for o in [*fixed, *out] if o["type"] in FRONT):
            out.append(e)
    shown = []
    for x in (reply.get("pictures") or [])[:4]:
        r = span(x) if isinstance(x, dict) else None
        get = lambda k, n: str(x.get(k) or "").strip()[:n]  # noqa: E731
        topic, heard = (get("topic", 40).lower(), get("heard", 80)) if r else ("", "")
        if not r or not topic or not heard or not _is_spoken(heard, words, r) or not _role_is_spoken(topic, words, r):
            continue  # nothing in the talk supports this picture
        e = {"type": "media", "w0": r[0], "w1": r[1], "layout": "behind", "query": topic, "search": get("search", 80) or topic, "scene": get("scene", 400) or topic,
             "meaning": get("meaning", 200) or topic}
        if not any(_overlaps(e, o) for o in [*(o for o in fixed if o.get("behind") or o["type"] == "media"), *shown]):
            shown.append(e)
    return out + shown, None


def make_plan(p, tmap):
    """(elements, options, note) for a freshly cut project."""
    pack = clients.load(p["client"])
    words = p["words"]
    kept = {i for i, w in enumerate(words) if tmap.kept(w["start"], w["end"]) >= 0.5}
    # Rules read the talk as it is after the cut, then point back at the original words.
    order = sorted(kept)
    fixed = [{**e, "w0": order[e["w0"]], "w1": order[e["w1"]], **({"lines": [{**x, "w": order[x["w"]]} for x in e["lines"]]} if "lines" in e else {})}
             for e in rule_elements([words[i] for i in order])]
    clips = [{**e, "w0": order[e["w0"]], "w1": order[e["w1"]]} for e in meaning_clips([words[i] for i in order])]
    # The model name and the price sit behind the head too; a picture there would cover them.
    clips = [c for c in clips if not any(_overlaps(c, e) for e in fixed if e.get("behind"))][:4]
    extra, note = ai_elements(words, fixed + clips, pack, kept)
    extra = [e for e in extra if e["type"] != "media" or not any(_overlaps(e, c) for c in clips)]
    fixed += clips
    plan = sorted(fixed + extra, key=lambda e: e["w0"])
    used, empty = set(), []
    for k, e in enumerate(plan):
        e["id"] = f"e{k + 1}"
        e.setdefault("enabled", True)
        if e["type"] == "media":
            e["file"] = clients.find_media(pack, e["query"], None, used)
            used.add(e["file"])
            if not e["file"]:
                empty.append(e)

    def fill(e):
        got = pictures.find(pack, e["query"], e["search"], e["scene"], e["meaning"])
        if got:
            e.update(file=got["file"], source=got["source"], unsure=not got["checked"])
    with stop.Pool(3) as pool:
        list(pool.map(fill, empty[:4]))
    if any(not e.get("file") for e in empty):
        ready = pictures.sources()
        hint = "" if ready["video"] or ready["generate"] else " Add the free PIXABAY_API_KEY (real clips) or Cloudflare keys (generated pictures) to .env to fill them automatically."
        note = " ".join(x for x in (note, "No fitting picture was found for " + ", ".join(e["query"] for e in empty if not e.get("file")) + "." + hint) if x)
    welcome = next((i for i in order if romanize(display_word(words[i], "Tanglish")).lower().startswith(("welcome", "velkam"))), None)
    if welcome is not None and not any(e["type"] == "media" and e["w0"] <= welcome <= e["w1"] for e in plan):
        name = clients.find_media(pack, "welcome visit store", "card", used)
        if name:
            back = order[max(0, order.index(welcome) - 4)]
            plan.append({"id": f"e{len(plan) + 1}", "type": "media", "w0": back, "w1": welcome, "layout": "card", "query": "welcome", "file": name,
                         "enabled": True})
    if any(e.get("check") for e in plan):
        note = " ".join(x for x in (note, "Check the specs on screen: a number was hard to hear.") if x)
    options = dict(pack["options"])
    if any(e.get("money") or e["type"] == "price" for e in plan):
        # Budget videos wear the second look: lime specs, clean edges, the model name on the chest.
        options.update(spec_style="lime", dark_edges=False, model_behind=False)
        for e in plan:
            if e.get("bottom") == "Friends":
                e["thin"] = False
    for e in plan:
        if e["type"] == "model":
            e["behind"] = bool(options.get("model_behind", True))
    return plan, options, note


def after_goodbye(words):
    """Indices of words spoken after "tata": the camera is being put away, none of it belongs in the video."""
    bye = [i for t, i in _tokens(words, "") if t == "tata"]
    return list(range(bye[-1] + 1, len(words))) if bye and len(words) - bye[-1] <= 6 else []


def chosen(e):
    """(from, to) in seconds of the part of a clip the editor picked, or None for the clip from its start."""
    if e.get("c1") is None:
        return None
    a, b = max(0.0, float(e.get("c0") or 0)), float(e["c1"])
    return (round(a, 3), round(b, 3)) if b - a >= 0.2 else None


def timed(plan, words, tmap):
    """Elements with their start and end on the edited timeline. Manual times (t0/t1) win over the words."""
    out = []
    for e in plan:
        if not e.get("enabled", True):
            continue
        w0, w1 = (min(max(0, int(e[k])), len(words) - 1) for k in ("w0", "w1"))
        if e.get("t0") is None and tmap.kept(words[w0]["start"], words[w1]["end"]) < 0.3:
            continue  # its words were cut away
        a = float(e["t0"]) if e.get("t0") is not None else max(0.0, tmap.to_edit(words[w0]["start"]) - 0.06)
        b = float(e["t1"]) if e.get("t1") is not None else tmap.until(words[w0]["start"], words[w1]["end"]) + (HOLD if e["type"] != "media" else 0.15)
        least = 1.6 if e["type"] == "media" else 0.55
        part = chosen(e) if e["type"] == "media" else None
        if part and e.get("t1") is None:  # the picture, and the red line with it, lasts exactly as long as the chosen part
            b, least = a + part[1] - part[0], 0.4
        x = {**e, "start": a, "end": min(max(b, a + least), tmap.duration)}
        if e["type"] == "media":  # how long the words alone would show it
            x["spoken"] = round(max(1.6, tmap.until(words[w0]["start"], words[w1]["end"]) + 0.15 - a), 2)
        if e.get("lines"):
            by = float(e.get("moved") or 0)  # the whole title was moved on the timeline: its lines go along
            x["lines"] = [{**ln, "at": max(a, tmap.to_edit(words[min(int(ln["w"]), len(words) - 1)]["start"]) - 0.06 + by)} for ln in e["lines"]]
            if by:
                x["lines"] = [{**ln, "at": max(a, min(ln["at"], x["end"] - 0.3))} for ln in x["lines"]]
        out.append(x)
    out.sort(key=lambda e: e["start"])
    front = [e for e in out if e["type"] in FRONT]
    for e, nxt in zip(front, front[1:]):  # one title at a time: the old one leaves as the next arrives
        if e["end"] > nxt["start"] - 0.04 and e.get("t1") is None:
            e["end"] = max(e["start"] + 0.3, nxt["start"] - 0.04)
    # Pictures behind the speaker that follow each other share one line running across the whole stretch.
    band = [e for e in out if e["type"] == "media" and e["layout"] == "behind" and e.get("file")]
    for e, nxt in zip(band, band[1:]):
        if nxt["start"] - e["end"] < 0.35:
            e["end"] = nxt["start"] + min(0.6, nxt["end"] - nxt["start"])  # stays underneath while the next one slides over it
    for i, e in enumerate(band):
        e["line0"] = band[i - 1]["line0"] if i and band[i - 1]["end"] >= e["start"] - 0.001 else e["start"]
    for i in range(len(band) - 1, -1, -1):
        e = band[i]
        e["line1"] = band[i + 1]["line1"] if i + 1 < len(band) and band[i + 1]["line0"] == e["line0"] else e["end"]
    return [e for e in out if e["end"] > e["start"] + 0.2]
