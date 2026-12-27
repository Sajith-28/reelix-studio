"""
REELIX — kinetic captions in the exported video: words that arrive as they are spoken, gradient letters, one huge word
with a small line across it, a line or a word lit up while it is said.

frontend/src/lib/kinetic.js and components/KineticCaption.jsx draw the same thing on the page: change both together.
Every word is a set of LibASS events of its own. A gradient is the same word drawn in thin bands of slightly different
colour, each clipped to its strip.
"""
import math
import re
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from services.fonts import resolve_face

# How a word arrives: (milliseconds, scale, drop in em, turn in degrees, opacity, blur in em). Straight lines in between.
MOTIONS = {
    "none": [[0, 1, 0, 0, 1, 0]],
    "fade": [[0, 1, 0, 0, 0, 0], [140, 1, 0, 0, 1, 0]],
    "pop": [[0, 0.6, 0, 0, 0, 0], [60, 1.12, 0, 0, 1, 0], [120, 0.97, 0, 0, 1, 0], [180, 1, 0, 0, 1, 0]],
    "bounce": [[0, 0.3, 0.25, 0, 0, 0], [70, 1.22, -0.1, 0, 1, 0], [140, 0.92, 0.03, 0, 1, 0], [210, 1.05, 0, 0, 1, 0], [270, 1, 0, 0, 1, 0]],
    "rise": [[0, 1, 0.6, 0, 0, 0], [50, 1, 0.27, 0, 0.5, 0], [110, 1, 0.07, 0, 0.9, 0], [180, 1, 0, 0, 1, 0]],
    "drop": [[0, 1, -0.7, 0, 0, 0], [60, 1, -0.2, 0, 0.7, 0], [110, 1, 0.08, 0, 1, 0], [180, 1, 0, 0, 1, 0]],
    "blur": [[0, 1.14, 0, 0, 0, 0.3], [80, 1.06, 0, 0, 0.55, 0.13], [220, 1, 0, 0, 1, 0]],
    "slam": [[0, 2.2, 0, 0, 0, 0.08], [80, 0.94, 0, 0, 1, 0], [140, 1.04, 0, 0, 1, 0], [200, 1, 0, 0, 1, 0]],
    "tilt": [[0, 0.6, 0.2, -14, 0, 0], [80, 1.08, 0, 5, 1, 0], [150, 0.98, 0, -2, 1, 0], [210, 1, 0, 0, 1, 0]],
}
RAMP = 0.08
GAP = 0.26
BLOCK_STEPS = 6
BLUR = 1.18  # LibASS's \blur for a CSS blur of 1px (both the blur and the drop-shadow filter take a standard deviation)
SHEAR = 0.25  # the browser's slant for families without an italic
NON_WORD = r"[^\w\u0B80-\u0BFF]|_"
TAMIL = re.compile(r"[\u0B80-\u0BFF]")


def is_kinetic(style):
    return bool(style.get("kinetic")) and style.get("renderer") != "negative" and (style.get("mixBlendMode") or "normal") == "normal"


def number(value, usual):
    try:
        return usual if value is None else float(value)
    except (TypeError, ValueError):
        return usual


def bare(text):
    return re.sub(NON_WORD, "", str(text or "")).lower()


def is_key(text, keywords):
    clean = bare(text)
    return bool(clean) and any(isinstance(k, str) and bare(k) == clean for k in keywords or [])


def hero_index(words, keywords):
    """The huge word: the last highlighted one, else the longest (the later one of equals)."""
    best = 0
    for i, w in enumerate(words):
        if len(bare(w["text"])) >= len(bare(words[best]["text"])):
            best = i
    return next((i for i in range(len(words) - 1, -1, -1) if is_key(words[i]["text"], keywords)), best)


def face_of(style, role):
    if role == "small" and style.get("accentFontFamily"):
        return resolve_face(style["accentFontFamily"], style.get("accentWeight") or 400, bool(style.get("accentItalic")))
    return resolve_face(style.get("fontFamily") or "Montserrat", style.get("fontWeight"), bool(style.get("italic")))


@lru_cache(maxsize=64)
def _shaper(path):
    try:
        import uharfbuzz as hb
        with open(path, "rb") as f:
            face = hb.Face(f.read())
        return hb, hb.Font(face), face.upem
    except Exception:  # not installed: Pillow is close enough for Latin
        return None


@lru_cache(maxsize=4096)
def em_width(text, path):
    """Width of a word at font size 1. Shaped by HarfBuzz like the browser does: joined Tamil letters are narrower than their parts."""
    tool = _shaper(path)
    if tool:
        hb, font, upem = tool
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(font, buf)
        return sum(p.x_advance for p in buf.glyph_positions) / upem
    return ImageDraw.Draw(Image.new("L", (1, 1))).textlength(text, font=ImageFont.truetype(path, 200)) / 200


@lru_cache(maxsize=64)
def _middle(path):
    """How far the baseline lies below the middle of the browser's line box, at font size 1."""
    asc, desc = ImageFont.truetype(path, 1000).getmetrics()
    return (asc - desc) / 2000


def shown(word, style, role):
    from services.rendering import transform_text
    return transform_text(word["text"], (style.get("accentTransform") if role == "small" else None) or style.get("textTransform", "uppercase"))


def layout(words, style, limit, keywords=None):
    """Mirrors kineticLayout(): rows with everything in em of the caption's font size, `lefts` and `width` in em of the row's own."""
    per = max(1, int(number(style.get("maxWordsPerLine"), 3) or 3))
    line = number(style.get("lineHeight"), 1.05) or 1.05
    spacing = number(style.get("letterSpacing"), 0) / (number(style.get("fontSize"), 28) or 28)

    def measured(part, first, role, scale):
        face = face_of(style, role)
        texts = [shown(w, style, role) for w in part]
        widths = [em_width(t, face["path"]) + (0 if role == "small" else spacing) * len(t) for t in texts]
        return {"words": part, "texts": texts, "first": first, "role": role, "scale": scale, "face": face, "widths": widths,
                "lefts": [sum(widths[:i]) + GAP * i for i in range(len(widths))], "width": sum(widths) + GAP * max(0, len(part) - 1), "y": 0.0, "h": 0.0}

    def chunk(start, stop, role, scale):
        step = 1 if role == "one" else per
        return [measured(words[i:min(stop, i + step)], i, "base" if role == "one" else role, scale) for i in range(start, stop, step)]

    def fit(rows):
        widest = max((r["width"] * r["scale"] for r in rows), default=0)
        for r in rows:
            if widest > limit:
                r["scale"] *= limit / widest
            r["h"] = line * r["scale"]
        return rows

    kind = style.get("kineticLayout")
    if not words:
        return [], 0.0, 0.0
    if kind == "one":
        rows = fit(chunk(0, len(words), "one", 1.0))
    elif kind != "hero":
        rows = fit(chunk(0, len(words), "base", 1.0))
        for i, r in enumerate(rows):
            r["y"] = i * r["h"]
    else:
        at = hero_index(words, keywords)
        hero = measured([words[at]], at, "hero", 1.0)
        hero["scale"] = min(number(style.get("heroScale"), 3) or 3, limit / max(0.01, hero["width"]))
        hero["h"] = line * hero["scale"]
        small = number(style.get("accentScale"), 1) or 1
        before, after = fit(chunk(0, at, "small", small)), fit(chunk(at + 1, len(words), "small", small))
        cross = number(style.get("heroCross"), 0.2)
        if max((r["width"] * r["scale"] for r in before), default=0) > 0.7 * hero["width"] * hero["scale"]:
            cross = min(cross, -0.08)  # a long line would hide the word: it goes above it
        for i, r in enumerate(before):
            r["y"] = hero["h"] * cross - r["h"] / 2 - r["h"] * (len(before) - 1 - i)
        for i, r in enumerate(after):
            r["y"] = hero["h"] * number(style.get("heroAfter"), 0.86) - r["h"] / 2 + r["h"] * i
        rows = [*before, hero, *after]
        top = min(r["y"] for r in rows)
        for r in rows:
            r["y"] -= top
    return rows, max(r["y"] + r["h"] for r in rows), max(r["width"] * r["scale"] for r in rows)


def word_times(words, start, end):
    """[(start, next)]: the first word starts with the caption, and each lasts until the one after it."""
    known = any(isinstance(w.get("start"), (int, float)) for w in words)
    last, starts = start, []
    for i, w in enumerate(words):
        said = w.get("start")
        at = start if i == 0 else said if isinstance(said, (int, float)) else last if known else start + (end - start) * i / len(words)
        last = max(last, min(end, at))
        starts.append(last)
    return list(zip(starts, [*starts[1:], end]))


def sample_motion(name, ms):
    keys = MOTIONS.get(name) or MOTIONS["none"]
    if ms >= keys[-1][0]:
        return keys[-1][1:]
    if ms <= 0:
        return keys[0][1:]
    i = next(i for i, k in enumerate(keys) if k[0] > ms)
    a, b = keys[i - 1], keys[i]
    p = (ms - a[0]) / (b[0] - a[0])
    return [v + (b[j + 1] - v) * p for j, v in enumerate(a[1:])]


def clamp01(v):
    return max(0.0, min(1.0, v))


def word_state(style, w, cap_start, t):
    """Mirrors wordState(). `w`: start, next, row (start, next, last), hero, key, last."""
    since = w["start"] if style.get("reveal") == "word" else cap_start
    grow, drop, turn, seen, blur = sample_motion(style.get("motion"), (t - since) * 1000)
    lit = clamp01((t - w["start"]) / RAMP)
    calm = 0.0 if w["last"] else clamp01((t - w["next"]) / RAMP)
    active = t >= w["start"] and (w["last"] or t < w["next"])
    future, past = number(style.get("futureOpacity"), 1), number(style.get("pastOpacity"), 1)
    emphasis, boxed = style.get("emphasis") or "word", style.get("highlightMode") == "box"
    row_start, row_next, row_last = w["row"]
    return {
        "opacity": seen * (future + (1 - future) * lit) * (1 + (past - 1) * calm) if t >= since else 0.0,
        "scale": grow * (1 + (number(style.get("activeScale"), 1) - 1) * lit * (1 - calm)),
        "drop": drop, "turn": turn, "blur": blur, "active": active, "said": t >= w["start"], "boxed": boxed and active,
        "strong": active or (w["key"] and not boxed) if emphasis == "word"
        else t >= row_start and (row_last or t < row_next) if emphasis == "row" else w["hero"] if emphasis == "hero" else False,
    }


def rgba(value, usual=(255, 255, 255)):
    from services.rendering import hex_to_rgb
    parts = re.findall(r"[\d.]+", value) if isinstance(value, str) and value.strip().startswith("rgba") else []
    return hex_to_rgb(value, usual), float(parts[3]) if len(parts) > 3 else 1.0


def ass_colour(rgb):
    return "&H%02X%02X%02X&" % (rgb[2], rgb[1], rgb[0])


def rounded(w, h, r):
    r = max(0.0, min(r, h / 2, w / 2))
    k = r * 0.4477
    return (f"m {r:.1f} 0 l {w - r:.1f} 0 b {w - k:.1f} 0 {w:.1f} {k:.1f} {w:.1f} {r:.1f} l {w:.1f} {h - r:.1f} b {w:.1f} {h - k:.1f} {w - k:.1f} {h:.1f} {w - r:.1f} {h:.1f} "
            f"l {r:.1f} {h:.1f} b {k:.1f} {h:.1f} 0 {h - k:.1f} 0 {h - r:.1f} l 0 {r:.1f} b 0 {k:.1f} {k:.1f} 0 {r:.1f} 0")


def clock(cs):
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def ass_script(captions, style, vid_w, vid_h):
    """The whole subtitle file for captions drawn in a kinetic style."""
    from services.rendering import TAMIL_FONTS, caption_words, max_width, transition_plan

    k = (vid_h / 520.0) if vid_h >= vid_w else (vid_w / 640.0)  # one design pixel, in pixels of the video
    em = number(style.get("fontSize"), 28) * k
    line = number(style.get("lineHeight"), 1.05) or 1.05
    position = style.get("position", "bottom")
    mid_x = vid_w * number(style.get("xPercent"), 50) / 100
    mid_y = vid_h * number(style.get("yPercent"), 15 if position == "top" else 50 if position == "center" else 82) / 100
    flip = -1 if style.get("flipH") else 1
    heroic, single = style.get("kineticLayout") == "hero", style.get("kineticLayout") == "one"
    plan = transition_plan(style.get("transition") or "None")
    stroke = number(style.get("strokeWidth"), 0) * k / 2
    kind, sh_blur, sh_dist = style.get("shadowType", "cinematic"), number(style.get("shadowBlur"), 14) * k, number(style.get("shadowDistance"), 4) * k
    sh_op, sh_col = number(style.get("shadowOpacity"), 0.9), rgba(style.get("shadowColor") or "#000000", (0, 0, 0))[0]
    # the same passes as buildShadowFilter(): (right, down, blur, opacity)
    shadows = {"none": [], "block": [], "hard": [(sh_dist, sh_dist, 0, sh_op)],
               "glow": [(0, 0, sh_blur, sh_op), (0, 0, sh_blur * 1.9, sh_op * 0.65)]}.get(
        kind, [(0, sh_dist, sh_blur, sh_op), (0, sh_dist * 1.5, sh_blur * 1.6, sh_op * 0.6)])
    glow_size = number(style.get("glowSize"), 0) * k
    white = "#ffffff"
    out = []

    def event(layer, a, b, tags, text):
        out.append(f"Dialogue: {layer},{clock(a)},{clock(b)},K,,0,0,0,,{{{tags}}}{text}")

    def block_state(t, cap_start):
        p = 1.0 if plan["seconds"] <= 0 else clamp01((t - cap_start) / plan["seconds"])
        return (plan["scale_from"] + (1 - plan["scale_from"]) * p, (1 - p) * 22 * k if plan["slide"] else 0.0, p if plan["fade"] else 1.0)

    for c in captions:
        words = caption_words(c, {**style, "textTransform": "none"})
        if not words:
            continue
        for w in words:
            w["text"] = re.sub(r"[{}\\]", "", w["text"])
        cap_start = float(c.get("start") or 0)
        cap_end = max(float(c.get("end") or 0), cap_start + 0.04)
        keywords = c.get("keywords") or []
        rows, high, wide = layout(words, style, vid_w * max_width(style) / em, keywords)
        times = word_times(words, cap_start, cap_end)
        back, back_alpha = rgba(style.get("backgroundColor"))
        if style.get("backgroundColor") not in (None, "", "transparent") and back_alpha > 0:
            pad = number(style.get("bgPadding"), 6) * k
            enter = cap_start + (plan["seconds"] if plan["animates"] else 0)
            for a, b in ((cap_start, min(enter, cap_end)), (min(enter, cap_end), cap_end)):
                if round(b * 100) <= round(a * 100):
                    continue
                (s0, d0, o0), (s1, d1, o1) = block_state(a, cap_start), block_state(b, cap_start)
                ms = round((b - a) * 1000)
                event(0, round(a * 100), round(b * 100),
                      f"\\an5\\bord0\\shad0\\1c{ass_colour(back)}\\move({mid_x:.1f},{mid_y + d0:.1f},{mid_x:.1f},{mid_y + d1:.1f})\\fscx{s0 * 100:.1f}\\fscy{s0 * 100:.1f}"
                      f"\\alpha&H{round(255 * (1 - o0 * back_alpha)):02X}&\\t(0,{ms},\\fscx{s1 * 100:.1f}\\fscy{s1 * 100:.1f}\\alpha&H{round(255 * (1 - o1 * back_alpha)):02X}&)\\p1",
                      rounded(wide * em + 3.2 * pad, high * em + 2 * pad, number(style.get("bgRadius"), 12) * k))

        for r in rows:
            size, face = r["scale"] * em, r["face"]
            stop = r["first"] + len(r["words"])
            row_times = (cap_start if r["first"] == 0 else times[r["first"]][0], times[stop - 1][1], stop == len(words))
            align = {"left": -1, "right": 1}.get(style.get("textAlign"), 0)
            row_left = -r["width"] * size / 2 + align * (wide * em - r["width"] * size) / 2
            row_mid = (r["y"] + r["h"] / 2 - high / 2) * em
            base = 20 if heroic and r["role"] == "small" else 1
            for j, word in enumerate(r["words"]):
                i, text = r["first"] + j, r["texts"][j]
                info = {"start": times[i][0], "next": times[i][1], "row": row_times, "hero": r["role"] == "hero", "key": is_key(word["text"], keywords), "last": i == len(words) - 1}
                wide_px = r["widths"][j] * size
                look = word.get("look") or {"dx": 0.0, "dy": 0.0, "size": 1.0, "rot": 0.0, "font": None}
                f, own_w = face, wide_px
                if look["font"] and (look["font"] in TAMIL_FONTS or not TAMIL.search(text)):
                    f = resolve_face(look["font"], style.get("fontWeight"), False)
                    own_w = em_width(text, f["path"]) * size
                spacing = 0.0 if r["role"] == "small" else number(style.get("letterSpacing"), 0) * k * r["scale"]
                home_x, home_y = row_left + r["lefts"][j] * size + wide_px / 2, row_mid
                nudge = _middle(f["path"]) * size - (f["win_asc"] - f["win_desc"]) * size / f["upem"] / 2
                since = info["start"] if style.get("reveal") == "word" else cap_start
                marks = {cap_start, cap_end, info["start"], info["start"] + RAMP, info["next"], info["next"] + RAMP, row_times[0], row_times[1], cap_start + plan["seconds"]}
                marks |= {since + key[0] / 1000 for key in MOTIONS.get(style.get("motion")) or MOTIONS["none"]}
                begin, finish = (cap_start if i == 0 else info["start"], info["next"]) if single else (cap_start, cap_end)
                cuts = sorted({round(m * 100) for m in marks if begin <= m <= finish} | {round(begin * 100), round(finish * 100)})
                spans = []
                for a, b in zip(cuts, cuts[1:]):
                    ends = [{**word_state(style, info, cap_start, t), "block": block_state(t, cap_start)} for t in (a / 100 + 1e-4, b / 100 - 1e-4)]
                    if max(e["opacity"] for e in ends) < 0.004:
                        continue
                    rest = {n: (round(v, 3) if isinstance(v, float) else v) for n, v in ends[0].items()} == {n: (round(v, 3) if isinstance(v, float) else v) for n, v in ends[1].items()}
                    if rest and spans and spans[-1][3] and spans[-1][1] == a and str(spans[-1][2][1]) == str(ends[0]):
                        spans[-1] = (spans[-1][0], b, spans[-1][2], True)
                    else:
                        spans.append((a, b, ends, rest))
                for a, b, ends, rest in spans:
                    ms, now = (b - a) * 10, ends[0]
                    poses = []
                    for e in ends:
                        grow, slide, seen = e["block"]
                        turn = math.radians(e["turn"] + look["rot"])
                        lean = math.radians(look["rot"])
                        scale = e["scale"] * look["size"]
                        # the motion's drop happens inside the word's own turn and size, like the CSS transform
                        fall = e["drop"] * size * look["size"]
                        x = home_x + look["dx"] * vid_w - math.sin(lean) * fall
                        y = home_y + look["dy"] * vid_h + math.cos(lean) * fall
                        poses.append({"x": mid_x + flip * x * grow, "y": mid_y + y * grow + slide, "scale": scale * grow, "turn": turn * flip, "seen": e["opacity"] * seen, "blur": e["blur"] * size * scale})
                    p, q = poses
                    font = (f"\\fn{f['ass_family']}\\fs{size * f['size_ratio']:.1f}\\b{1 if f['bold'] else 0}\\i{1 if f['italic'] else 0}\\fsp{spacing:.2f}"
                            + ("\\fry180" if flip < 0 else "") + (f"\\fax{SHEAR}" if f["synth_italic"] else ""))

                    def put(layer, colour, dx=0.0, dy=0.0, blur=0.0, strength=1.0, border=0.0, clip="", shape=None, off=nudge, look_font=font):
                        def at(o):
                            return o["x"] - math.sin(o["turn"]) * off * o["scale"] + dx, o["y"] + math.cos(o["turn"]) * off * o["scale"] + dy

                        def pose(o):
                            soft = min(100.0, math.hypot(blur, o["blur"]) * BLUR)
                            return (f"\\fscx{o['scale'] * 100:.1f}\\fscy{o['scale'] * 100:.1f}\\frz{-math.degrees(o['turn']):.2f}"
                                    f"\\alpha&H{round(255 * (1 - clamp01(o['seen'] * strength))):02X}&\\blur{soft:.1f}")
                        (x0, y0), (x1, y1) = at(p), at(q)
                        where = f"\\pos({x0:.1f},{y0:.1f})" if rest else f"\\move({x0:.1f},{y0:.1f},{x1:.1f},{y1:.1f})"
                        change = "" if rest else f"\\t(0,{ms},{pose(q)})"
                        event(layer, a, b, f"\\an5\\q2{where}{look_font}\\bord{border:.1f}\\shad0\\1c{colour}\\3c{colour}{pose(p)}{change}{clip}" + ("\\p1" if shape else ""), shape or text)

                    edge = 0.0 if now["boxed"] else stroke
                    for n, (dx, dy, blur, strength) in enumerate(shadows):
                        put(base + n, ass_colour(sh_col), dx, dy, blur, strength, edge)
                    if now["strong"] and glow_size and not now["boxed"]:
                        tint = ass_colour(rgba(style.get("glowColor") or style.get("highlightColor") or "#facc15")[0])
                        put(base + 2, tint, 0, 0, glow_size * 2, 0.55)
                        put(base + 3, tint, 0, 0, glow_size, 0.9)
                    if now["boxed"]:
                        put(base + 4, ass_colour(rgba(style.get("highlightBg") or "#facc15")[0]), look_font="", off=0.0,
                            shape=rounded(own_w + 0.34 * size, (line + 0.06) * size, number(style.get("bgRadius"), 8) * k))
                        put(base + 7, ass_colour(rgba(style.get("highlightTextColor") or "#0b0b0b")[0]))
                        continue
                    if kind == "block" and sh_dist > 0:
                        for n in range(BLOCK_STEPS, 0, -1):
                            put(base + 5, ass_colour(sh_col), sh_dist * 0.6 * n / BLOCK_STEPS, sh_dist * n / BLOCK_STEPS, 0, 1, edge)
                    if edge > 0:
                        put(base + 6, ass_colour(rgba(style.get("strokeColor") or "#000000", (0, 0, 0))[0]), border=edge)

                    small = r["role"] == "small"
                    if now["strong"]:
                        first, second = style.get("highlightColor") or "#facc15", style.get("highlightColor2")
                    elif not now["said"] and style.get("futureColor"):
                        first, second = style["futureColor"], None if small else style.get("color2")
                    else:
                        first, second = (style.get("accentColor") if small else None) or style.get("color") or white, None if small else style.get("color2")
                    first = rgba(first)[0]
                    if not second:
                        put(base + 7, ass_colour(first))
                        continue
                    second = rgba(second)[0]
                    across = style.get("gradientDir") == "x"
                    s = (p["scale"] + q["scale"]) / 2
                    cx, cy, turn = (p["x"] + q["x"]) / 2, (p["y"] + q["y"]) / 2, (p["turn"] + q["turn"]) / 2
                    if across:
                        from_, to = (-own_w / 2 - r["lefts"][j] * size) * s, (-own_w / 2 + (r["width"] - r["lefts"][j]) * size) * s
                        low, top = -own_w / 2 * s, own_w / 2 * s
                    else:
                        from_, to = -0.3 * line * size * s, 0.3 * line * size * s
                        low, top = from_, to
                    bands = max(4, min(40, round((top - low) / 9)))
                    far = 2 * max(vid_w, vid_h)
                    edges = [low + (top - low) * n / bands for n in range(bands + 1)]
                    straight = abs(turn) < 0.002
                    for n in range(bands):
                        middle = clamp01(((edges[n] + edges[n + 1]) / 2 - from_) / max(1e-6, to - from_))
                        colour = ass_colour([round(u + (v - u) * middle) for u, v in zip(first, second)])
                        e0, e1 = -far if n == 0 else edges[n], far if n == bands - 1 else edges[n + 1] + (0 if straight else 1.2)  # slanted edges are soft: overlap them
                        if straight:  # even pixels, so that neighbouring strips meet without a seam: video keeps colour for pairs of rows
                            if across and flip < 0:
                                e0, e1 = -e1, -e0
                            lo, hi = (2 * round(((cx if across else cy) + e) / 2) for e in (e0, e1))
                            lo, hi = max(0, lo), min(vid_w if across else vid_h, hi)
                            if hi <= lo:
                                continue
                            clip = f"\\clip({lo},0,{hi},{vid_h})" if across else f"\\clip(0,{lo},{vid_w},{hi})"
                        else:
                            corners = [(e0, -far), (e1, -far), (e1, far), (e0, far)] if across else [(-far, e0), (far, e0), (far, e1), (-far, e1)]
                            spun = [(cx + flip * u * math.cos(turn) - v * math.sin(turn), cy + flip * u * math.sin(turn) + v * math.cos(turn)) for u, v in corners]
                            clip = "\\clip(4,m " + " l ".join(f"{round(x * 8)} {round(y * 8)}" for x, y in spun) + ")"
                        put(base + 7, colour, clip=clip)

    head = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {vid_w}", f"PlayResY: {vid_h}", "ScaledBorderAndShadow: yes", "WrapStyle: 2", "", "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
            "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            "Style: K,Montserrat,40,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1", "", "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    return "\n".join([*head, *out])
