"""
REELIX — pictures that mean what is being said.

A picture is only shown for a reason that can be pointed at in the talk: a ROLE that is really named ("video editing",
"music production", "developer") or a FEELING / ACTION in the words ("udhane purchase pannaaru" = bought on the spot).
Sources, best first: the client's own library, real footage (Pexels), a generated picture (Cloudflare FLUX), a free photo
(Openverse). Gemini then looks at the candidates and picks the one that fits, or none. No fit, no picture.
"""

import base64
import io
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from itertools import zip_longest
from urllib.parse import urlparse

import httpx
from PIL import Image

from services import clients, stop
from services.audio import get_ffmpeg_bin
from services.keys import get_key
from services.llm import ask_json

AGENT = {"User-Agent": "video-editor/1.0"}
STYLE = ("Cinematic candid photograph, South Indian setting, warm practical lights, shallow depth of field, rich colours, the main subject "
         "on the left third of a wide frame, no text, no logos, no watermark. ")

# role → (words that name it, footage search, scene to generate)
ROLES = {
    "video editing": (r"edit(ing|or)|edittor|video production|premiere|davinci|after effects", "video editor working computer timeline",
                      "a young video editor at a desk, a large monitor showing a colourful editing timeline, laptop and headphones"),
    "music production": (r"music|sound production|song|beats|logic pro|studio recording|audio", "music producer home studio laptop",
                         "a music producer wearing headphones in a home studio, laptop with a music session, keyboard and mixing desk, purple light"),
    "dj": (r"\bdj\b|dee ?jay", "dj mixing music party", "a DJ with headphones playing at a lively party, hands on the mixer, colourful stage lights"),
    "developer": (r"develop(er|ment|ing)?|coding|coder|program(mer|ming)|software|app build", "software developer coding laptop night",
                  "a young software developer typing at night, two monitors full of colourful code glowing on the face"),
    "designer": (r"design(er|ing)?|photoshop|illustrator|figma|graphic", "graphic designer working tablet computer",
                 "a graphic designer drawing on a tablet, bright poster artwork on a big screen"),
    "photographer": (r"photograph(er|y)|photo edit|lightroom", "photographer editing photos laptop", "a photographer choosing pictures on a laptop, camera on the desk"),
    "student": (r"student|college|school|study|padikk", "college student studying laptop", "a college student studying with a laptop in a library, books and coffee"),
    "gaming": (r"gam(e|er|ing)|streaming", "gamer playing computer game", "an excited gamer playing on a glowing screen, neon lights"),
    "3d animation": (r"\b3d\b|animat(ion|or)|blender|maya|render", "3d animator working computer", "a 3D artist sculpting a character on a large monitor"),
    "business": (r"business|office|meeting|entrepreneur|accounts?|excel", "business owner working laptop office", "a confident young business owner working on a laptop in a modern office"),
    "travel": (r"travel|journey|carry panna|light ?weight", "man travelling with backpack laptop train",
               "a young traveller with a backpack using a thin laptop beside a train window, green hills outside"),
    "multitasking": (r"multi ?task", "busy person multitasking computer screens", "a focused creator with many windows open across two screens"),
}
FEELINGS = {
    "instant purchase": (r"ud+h?an(e|ae|aye|adi)|uth?ane|on the spot|spot-la|immediate|parth?thaa?r?u? .*pidi", "happy customer buying shopping bag store",
                         "a delighted customer in a small laptop shop grabbing a new laptop box over the counter without a second thought, shopkeeper smiling"),
    "joy": (r"santho?sham|happy|semma? happy|magizh", "excited man celebrating joy", "a young man jumping with joy, arms in the air, confetti"),
    "surprise": (r"shock|surprise|aachari|nambave|nambamudiya", "surprised shocked man reaction", "a man with wide eyes and open mouth, completely amazed by what he sees"),
    "money saved": (r"kammi vilai|kammiyaana|cheap|save panna|offer|discount|labam", "saving money piggy bank happy", "a smiling man dropping coins into a piggy bank, banknotes on the table"),
    "waiting": (r"kaathu|wait panni|romba naal", "man waiting impatient clock", "a bored man waiting on a bench beside a big wall clock"),
    "confusion": (r"kuzhap|confus|edhu vaang|enna vaang", "confused man thinking choice", "a puzzled man scratching his head in front of shelves full of laptops"),
    "trust": (r"nambi|nambikkai|trust|warranty|guarantee", "handshake trust business shop", "two men shaking hands warmly across a shop counter"),
    "fast": (r"fast-aa|speed-aa|vegam|vega ?maa", "fast speed light trails", "light trails racing through a city at night, extreme sense of speed"),
}


# A plainer search, tried first: stock libraries are filed by what is seen, not by what is felt.
AGAIN = {
    "instant purchase": "credit card payment", "surprise": "surprised face", "money saved": "counting money", "waiting": "waiting clock",
    "confusion": "thinking man", "trust": "handshake business", "fast": "speed lights night",
    "video editing": "video editing", "multitasking": "busy office computer", "joy": "happy celebration", "travel": "travel backpack",
}


def sources() -> dict:
    """Which picture sources are ready (booleans only)."""
    return {"video": bool(get_key("PIXABAY_API_KEY") or get_key("PEXELS_API_KEY")), "generate": bool(get_key("CLOUDFLARE_ACCOUNT_ID") and get_key("CLOUDFLARE_API_TOKEN")), "photo": True}


def reasons(text: str):
    """[(kind, name, position in text)] for every role and feeling that is really in the words."""
    found = []
    for kind, table in (("role", ROLES), ("feeling", FEELINGS)):
        for name, (pattern, _, _) in table.items():
            m = re.search(pattern, text, re.I)
            if m:
                found.append((kind, name, m.start(), m.end()))
    return sorted(found, key=lambda f: f[2])


def brief(name: str):
    """(footage search, scene) for a known role or feeling, else None."""
    row = ROLES.get(name) or FEELINGS.get(name)
    return row[1:] if row else None


def named_role(query: str):
    """The role a picture idea is about, if any."""
    return next((n for n, (p, _, _) in ROLES.items() if n in query.lower() or re.search(p, query, re.I)), None)


# ───────────────────────────── candidates ─────────────────────────────

def _thumb(data: bytes) -> bytes:
    im = Image.open(io.BytesIO(data)).convert("RGB")
    im.thumbnail((512, 512))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=80)
    return out.getvalue()


def pexels(search: str):
    """Real clips: [{"thumb", "link", "credit"}]. Free key, free for commercial use."""
    key = get_key("PEXELS_API_KEY")
    if not key:
        return []
    params = {"query": search, "orientation": "landscape", "size": "medium", "per_page": 12}
    try:
        res = stop.call(httpx.get, "https://api.pexels.com/v1/videos/search", params=params, headers={"Authorization": key, **AGENT}, timeout=15)
        if res.status_code == 404:
            res = stop.call(httpx.get, "https://api.pexels.com/videos/search", params=params, headers={"Authorization": key, **AGENT}, timeout=15)
        res.raise_for_status()
        out = []
        for v in res.json().get("videos", []):
            files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4" and 960 <= (f.get("width") or 0) <= 2000]
            if files and (v.get("duration") or 0) >= 3:
                f = min(files, key=lambda f: abs(f["width"] - 1920))
                out.append({"image": v.get("image"), "link": f["link"], "credit": f"Pexels / {(v.get('user') or {}).get('name')} / {v.get('url')}"})
        return out[:6]
    except (httpx.HTTPError, ValueError, KeyError) as e:
        print(f"[pictures] pexels: {type(e).__name__}")
        return []


_PIXABAY_CACHE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "temp", "pixabay.json")
_pixabay_lock = threading.Lock()


def _pixabay_hits(kind: str, search: str, key: str):
    """Search results, kept for 24 hours as Pixabay asks. The key itself is never written down."""
    name, now = f"{kind}|{search.lower()}", time.time()
    with _pixabay_lock:
        try:
            with open(_PIXABAY_CACHE, encoding="utf-8") as f:
                kept = {k: v for k, v in json.load(f).items() if now - v["at"] < 86400}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            kept = {}
        if name not in kept:
            extra = {"video_type": "film"} if kind == "videos" else {"image_type": "photo", "orientation": "horizontal", "min_width": 1000}
            res = stop.call(httpx.get, "https://pixabay.com/api/" + ("videos/" if kind == "videos" else ""), timeout=15, headers=AGENT,
                            params={"key": key, "q": search[:100], "safesearch": "true", "per_page": 20, **extra})
            res.raise_for_status()
            kept[name] = {"at": now, "hits": res.json().get("hits", [])}
            os.makedirs(os.path.dirname(_PIXABAY_CACHE), exist_ok=True)
            with open(_PIXABAY_CACHE, "w", encoding="utf-8") as f:
                json.dump(kept, f)
        return kept[name]["hits"]


def pixabay(search: str, kind="videos", most=6):
    """Real clips or photos: [{"image", "link", "credit"}]. Free key, free for commercial use."""
    key = get_key("PIXABAY_API_KEY")
    if not key:
        return []
    words, out = search.split(), []
    # Every word must match there, so a long description is shortened until something turns up.
    for q in dict.fromkeys(" ".join(words[:n]) for n in (len(words), 3, 2)):
        try:
            hits = _pixabay_hits(kind, q, key)
        except (httpx.HTTPError, ValueError) as e:
            print(f"[pictures] pixabay: {type(e).__name__} {getattr(getattr(e, 'response', None), 'status_code', '')}")
            break
        for h in hits:
            credit = f"Pixabay / {h.get('user')} / {h.get('pageURL')}"
            if kind == "videos":
                sizes = h.get("videos") or {}
                f = next((sizes[s] for s in ("medium", "small", "large") if (sizes.get(s) or {}).get("url")), None)
                if f and (h.get("duration") or 0) >= 3 and (f.get("width") or 0) >= (f.get("height") or 0):
                    out.append({"image": f.get("thumbnail"), "link": f["url"], "credit": credit})
            elif h.get("largeImageURL"):
                small = str(h.get("previewURL") or "")  # their picture server; the other addresses are refused after a few in a row
                out.append({"image": small.replace("_150.", "_640.") if "cdn.pixabay.com" in small else h.get("webformatURL"), "link": h["largeImageURL"], "credit": credit})
        out = list({o["link"]: o for o in out}.values())
        if len(out) >= min(most, 12) - 2:
            break
    return out[:most]


def _photo(option, patient=False):
    """Downloads a stock photo to keep: the option with its bytes, or None. `patient`: waits when the archive asks to slow down."""
    host = urlparse(option["link"]).hostname or ""
    if urlparse(option["link"]).scheme != "https" or not (host == "pixabay.com" or host.endswith(".pixabay.com")):
        return None
    for wait in (0, 1.5, 3, 6) if patient else (0,):
        try:
            if wait:
                stop.call(time.sleep, wait)
            data = stop.call(httpx.get, option["link"], timeout=15, follow_redirects=True, headers=AGENT).content
            Image.open(io.BytesIO(data)).verify()
            return {**option, "bytes": data}
        except (httpx.HTTPError, OSError, ValueError):
            continue
    return None


def generate(scene: str, seed: int = 0):
    """One generated picture as JPEG/PNG bytes, or None (Cloudflare Workers AI, about 95 free pictures a day)."""
    account, token = get_key("CLOUDFLARE_ACCOUNT_ID"), get_key("CLOUDFLARE_API_TOKEN")
    if not (account and token and re.fullmatch(r"[0-9a-f]{32}", account)):
        return None
    base, head = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/black-forest-labs/", {"Authorization": f"Bearer {token}"}
    prompt = (STYLE + scene)[:2000]
    for model, how in (("flux-2-klein-4b", {"files": {k: (None, str(v)) for k, v in {"prompt": prompt, "width": 1248, "height": 704, **({"seed": seed} if seed else {})}.items()}}),
                       ("flux-1-schnell", {"json": {"prompt": prompt, "steps": 6, **({"seed": seed} if seed else {})}})):
        try:
            res = stop.call(httpx.post, base + model, headers=head, timeout=60, **how)
            body = res.json()
            data = base64.b64decode((body.get("result") or {}).get("image") or "")
            im = Image.open(io.BytesIO(data)).convert("RGB")
            if im.convert("L").getextrema()[1] > 30:  # a filtered request comes back as a black picture
                return data
        except (httpx.HTTPError, ValueError, OSError, AttributeError) as e:
            print(f"[pictures] {model}: {type(e).__name__}")
    return None


def openverse(search: str):
    """Public-domain photos: [{"bytes", "ext", "credit"}]."""
    out = []
    try:
        found = stop.call(httpx.get, "https://api.openverse.org/v1/images/", timeout=10, headers=AGENT,
                          params={"q": search, "license": "cc0,pdm", "page_size": 10, "mature": "false"}).json().get("results", [])
    except (httpx.HTTPError, ValueError):
        return []

    def fetch(r):
        try:
            if min(r.get("width") or 0, r.get("height") or 0) < 500 or not str(r.get("url", "")).startswith("https://"):
                return None
            img = stop.call(httpx.get, r["url"], timeout=8, follow_redirects=True, headers=AGENT)
            Image.open(io.BytesIO(img.content)).verify()
            return {"bytes": img.content, "credit": f"{r.get('title')} / {r.get('creator')} / {r.get('foreign_landing_url')}"} if len(img.content) < 12_000_000 else None
        except (httpx.HTTPError, OSError, ValueError):
            return None
    with stop.Pool(5) as pool:
        out = [r for r in pool.map(fetch, found[:6]) if r]
    return out[:5]


# ───────────────────────────── the judge ─────────────────────────────

def judge(meaning: str, thumbs):
    """Index of the picture that shows `meaning`, None when none does, or -1 when nobody could look at them."""
    if not thumbs:
        return None
    w = 384
    tiles = []
    for data in thumbs:
        im = Image.open(io.BytesIO(data)).convert("RGB")
        tiles.append(im.resize((w, max(1, round(im.height * w / im.width)))))
    sheet = Image.new("RGB", (w * len(tiles) + 12 * (len(tiles) - 1), max(t.height for t in tiles)), "white")
    for i, t in enumerate(tiles):
        sheet.paste(t, (i * (w + 12), 0))
    out = io.BytesIO()
    sheet.save(out, "JPEG", quality=82)
    reply, who = ask_json(
        f"An editor needs one picture for this moment of a laptop shop's Instagram Reel: {meaning}\n"
        f"The image shows {len(tiles)} candidate(s) side by side, numbered 1 to {len(tiles)} from left to right. A viewer must understand the connection within half a "
        "second. Reject anything only loosely related, anything with large text, watermarks or a wrong job or mood.\n"
        'Return only JSON: {"best": 2, "score": 8, "why": "short"} with score 0-10, or "best": 0 when none fits.', (out.getvalue(), "image/jpeg"), 12.0, True)
    if reply is None:
        return -1
    try:
        best, score = int(reply.get("best") or 0), float(reply.get("score") or 0)
    except (TypeError, ValueError):
        return -1
    return best - 1 if 1 <= best <= len(tiles) and score >= 6 else None


def shows(meaning: str, clip: bytes) -> bool:
    """True when real frames of the clip plainly show `meaning` (or when nobody could look)."""
    fd, path = tempfile.mkstemp(suffix=".mp4")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(clip)
        out = subprocess.run([get_ffmpeg_bin(), "-v", "error", "-i", path, "-vf", "fps=1,select='eq(n,0)+eq(n,1)+eq(n,2)',scale=400:-2,tile=3x1", "-frames:v", "1",
                              "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True, timeout=30).stdout
    except subprocess.TimeoutExpired:
        return False
    finally:
        os.remove(path)
    if not out:
        return False
    reply, _ = ask_json(
        f"Three moments of one video clip, left to right. It would play for two seconds in a laptop shop's Instagram Reel while the speaker talks about {meaning}\n"
        "Would a viewer understand the connection at once, without explanation? Say no to dark, blurred or empty shots, to the wrong job, action or mood, and to "
        'clips that only share the setting.\nReturn only JSON: {"score": 8, "why": "short"} with score 0-10.', (out, "image/jpeg"), 12.0, True)
    try:
        return reply is None or float(reply.get("score") or 0) >= 6
    except (TypeError, ValueError):
        return True


def _clip(link: str):
    """A stock clip as it was filmed, up to half a minute of it so the editor can choose a part: MP4 bytes or None."""
    host = urlparse(link).hostname or ""
    if urlparse(link).scheme != "https" or not host.endswith((".pexels.com", ".vimeo.com", ".vimeocdn.com", ".pixabay.com")):
        return None
    fd, path = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    try:
        p = subprocess.run([get_ffmpeg_bin(), "-y", "-v", "error", "-t", "30", "-i", link, "-an", "-c:v", "copy", "-movflags", "+faststart", path], capture_output=True, timeout=90)
        with open(path, "rb") as f:
            data = f.read()
        return data if p.returncode == 0 and len(data) > 20_000 else None
    except subprocess.TimeoutExpired:
        return None
    finally:
        os.remove(path)


def find(pack, topic: str, search: str, scene: str, meaning: str, wanted=("video", "generate", "photo"), layout="behind"):
    """
    Finds or makes the picture for one moment and stores it in the client's library under its topic.
    Returns {"file", "source", "checked"} or None when nothing fits.
    """
    tags = [topic]
    for source in wanted:
        if source == "video":
            tries = 0
            for look in dict.fromkeys((AGAIN.get(topic.lower(), search), search)):
                loose = (f'"{topic}", for example: {scene}. Or simply: {look}. This is stock footage, so the place, the people and the product may differ, '
                         "but the job, the action or the feeling must be plainly right.")
                both = pexels(look), pixabay(look)
                options = [o for pair in zip_longest(*both) for o in pair if o][:7]
                with stop.Pool(7) as pool:
                    seen = [(o, t) for o, t in zip(options, pool.map(lambda o: _try_thumb(o["image"]), options)) if t]
                while seen and tries < 4:
                    pick = judge(loose, [t for _, t in seen])
                    if pick is None:
                        break
                    option, _ = seen.pop(max(0, pick))
                    tries += 1
                    data = _clip(option["link"])
                    # A thumbnail can promise more than the clip shows, so the clip itself has to pass as well.
                    if data and (pick < 0 or shows(loose, data)):
                        return {"file": clients.add_media(pack, topic + ".mp4", data, tags, layout, option["credit"]), "source": "video", "checked": pick >= 0}
        elif source == "generate":
            for seed in (0, 77):
                data = generate(scene, seed)
                if not data:
                    break
                pick = judge(meaning, [_thumb(data)])
                if pick is not None:
                    ext = ".png" if data[:4] == b"\x89PNG" else ".jpg"
                    return {"file": clients.add_media(pack, topic + ext, data, tags, layout, "Generated picture"), "source": "generate", "checked": pick >= 0}
        elif source == "photo":
            with stop.Pool(6) as pool:
                options = [o for o in pool.map(_photo, pixabay(search, "photos")) if o] or openverse(search)
            pick = judge(meaning, [_thumb(o["bytes"]) for o in options])
            if pick is not None and pick >= 0:  # free photo archives are hit and miss: only with a yes from the judge
                ext = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}.get(Image.open(io.BytesIO(options[pick]["bytes"])).format)
                if ext:
                    return {"file": clients.add_media(pack, topic + ext, options[pick]["bytes"], tags, layout, options[pick]["credit"]), "source": "photo", "checked": True}
    return None


def _try_thumb(url):
    try:
        return _thumb(stop.call(httpx.get, url, timeout=10, follow_redirects=True, headers=AGENT).content)
    except (httpx.HTTPError, OSError, ValueError, TypeError):
        return None
