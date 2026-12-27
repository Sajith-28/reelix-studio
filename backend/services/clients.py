"""REELIX — client packs: everything that makes one client's videos look like that client's videos.

backend/clients/<id>/client.json  rules and switches
                    logo.png, endcard.jpg, grade.cube
                    fonts/     ThinSerif.ttf, Wide.ttf, Heavy.ttf, Italic.ttf (drop in the real font files to override)
                    library/   photos and clips with their tags in library.json; grows every time media is added
"""

import json
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "clients"))
FONTS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "fonts"))
MEDIA = {".jpg", ".jpeg", ".png", ".webp", ".mp4", ".mov", ".webm", ".m4v"}


def folder(client_id):
    if not re.fullmatch(r"[a-z0-9_-]{1,40}", client_id or "") or not os.path.isfile(os.path.join(ROOT, client_id, "client.json")):
        raise ValueError("Unknown client.")
    return os.path.join(ROOT, client_id)


def load(client_id):
    path = folder(client_id)
    with open(os.path.join(path, "client.json"), encoding="utf-8") as f:
        return {**json.load(f), "id": client_id, "path": path}


def all_clients():
    if not os.path.isdir(ROOT):
        return []
    return [{"id": d, "name": load(d)["name"]} for d in sorted(os.listdir(ROOT)) if os.path.isfile(os.path.join(ROOT, d, "client.json"))]


def font(pack, role):
    """The client's own font file for a role, else the closest free one."""
    for ext in (".ttf", ".otf"):
        own = os.path.join(pack["path"], "fonts", role + ext)
        if os.path.isfile(own):
            return own
    windows = os.path.join(os.environ.get("SystemRoot", "C:/Windows"), "Fonts", "impact.ttf")
    return {"Heavy": windows if os.path.isfile(windows) else os.path.join(FONTS, "Anton-Regular.ttf"),
            "Italic": os.path.join(FONTS, "PlayfairDisplay-BlackItalic.ttf"),
            "ThinSerif": os.path.join(FONTS, "InstrumentSerif-Italic.ttf"),
            "ThinRoman": os.path.join(FONTS, "InstrumentSerif-Regular.ttf"),
            "Wide": os.path.join(FONTS, "BaiJamjuree-Bold.ttf")}[role]


ROLES = {"Heavy": "Bold white", "Italic": "Lime italic", "ThinSerif": "Thin italic", "ThinRoman": "Tall thin", "Wide": "Wide specs"}


def font_file(pack, choice):
    """File of a picked font: "client:Heavy" for one of the client's own, or "Poppins:900:i" from the app's library. None when unset."""
    if not choice:
        return None
    if choice.startswith("client:"):
        return font(pack, choice[7:]) if choice[7:] in ROLES else None
    from services import fonts
    family, weight, slant = (choice.split(":") + ["", ""])[:3]
    if not fonts.font_index().get(fonts._norm(family)):
        return None
    return fonts.resolve_face(family, int(weight) if weight.isdigit() else None, slant == "i")["path"]


def save_font(client_id, slot, choice):
    """Remembers a font for one kind of line in every coming video of this client; an empty choice forgets it."""
    pack = load(client_id)
    if choice and not font_file(pack, choice):
        raise ValueError("Unknown font.")
    if not re.fullmatch(r"[a-z]{2,12}\.[a-z]{2,12}", slot):
        raise ValueError("Unknown title.")
    path = os.path.join(pack["path"], "client.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    chosen = data.setdefault("title_fonts", {})
    chosen.pop(slot, None)
    if choice:
        chosen[slot] = choice
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(path + ".tmp", path)
    return chosen


def library(pack):
    """{file name: {"tags", "layout"}} for the files that really exist."""
    base = os.path.join(pack["path"], "library")
    try:
        with open(os.path.join(base, "library.json"), encoding="utf-8") as f:
            index = json.load(f)
    except (OSError, ValueError):
        index = {}
    if os.path.isdir(base):
        for name in os.listdir(base):
            if os.path.splitext(name)[1].lower() in MEDIA:
                index.setdefault(name, {"tags": [re.sub(r"[-_]+", " ", os.path.splitext(name)[0]).lower()], "layout": "behind"})
    return {k: v for k, v in index.items() if os.path.isfile(os.path.join(base, k))}


def media_path(pack, name):
    path = os.path.join(pack["path"], "library", os.path.basename(name or ""))
    return path if name and os.path.isfile(path) else None


def add_media(pack, name, data: bytes | None, tags, layout="behind", credit=None, path=None):
    """Stores a file in the client's library so the same topic finds it by itself next time. `path`: a file to move there instead of `data`."""
    stem, ext = os.path.splitext(os.path.basename(name or "media"))
    ext = ext.lower()
    if ext not in MEDIA:
        raise ValueError(f"{ext or 'This file type'} is not supported. Use JPG, PNG, WEBP, MP4 or MOV.")
    stem = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")[:40] or "media"
    base, final, n = os.path.join(pack["path"], "library"), stem + ext, 2
    os.makedirs(base, exist_ok=True)
    while os.path.exists(os.path.join(base, final)):
        final, n = f"{stem}-{n}{ext}", n + 1
    if path:
        os.replace(path, os.path.join(base, final))
    else:
        with open(os.path.join(base, final), "wb") as f:
            f.write(data)
    index = library(pack)
    index[final] = {"tags": sorted({t.strip().lower() for t in tags if t.strip()}), "layout": layout, **({"credit": credit} if credit else {})}
    with open(os.path.join(base, "library.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    return final


def find_media(pack, topic, layout=None, used=()):
    """
    The client's own file for a topic. Strict on purpose: every word of one of its tags must be in the topic (or the
    other way round), so a "video editing" clip never lands on a sentence about something else.
    """
    def words(text):
        return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 1}
    want, best = words(topic), None
    for name, info in library(pack).items():
        if name in used or (layout and info.get("layout") != layout):
            continue
        for tag in info.get("tags", []):
            have = words(tag)
            if have and want and (have <= want or want <= have) and (best is None or len(have & want) > best[0]):
                best = (len(have & want), name)
    return best[1] if best else None
