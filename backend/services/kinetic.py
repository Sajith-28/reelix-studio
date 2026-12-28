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
    "fade": [[0, 1, 0, 0, 0, 0], [40, 1, 0, 0, 0.36, 0], [80, 1, 0, 0, 0.64, 0], [130, 1, 0, 0, 0.878, 0], [200, 1, 0, 0, 1, 0]],
    "pop": [[0, 0.62, 0, 0, 0, 0], [30, 0.712, 0, 0, 0.6, 0], [60, 0.876, 0, 0, 1, 0], [90, 1.001, 0, 0, 1, 0], [120, 1.057, 0, 0, 1, 0], [160, 1.05, 0, 0, 1, 0], [200, 1.016, 0, 0, 1, 0], [250, 0.991, 0, 0, 1, 0], [310, 0.994, 0, 0, 1, 0], [380, 1, 0, 0, 1, 0]],
    "bounce": [[0, 0.25, 0.35, 0, 0, 0], [30, 0.444, 0.281, 0, 0.75, 0], [60, 0.814, 0.147, 0, 1, 0], [90, 1.108, 0.03, 0, 1, 0], [120, 1.221, -0.037, 0, 1, 0], [160, 1.147, -0.056, 0, 1, 0], [200, 1.005, -0.032, 0, 1, 0], [250, 0.934, -0.001, 0, 1, 0], [310, 0.984, 0.009, 0, 1, 0], [380, 1.02, 0.002, 0, 1, 0], [460, 1, 0, 0, 1, 0]],
    "rise": [[0, 1, 0.62, 0, 0, 0.1], [30, 1, 0.428, 0, 0.34, 0.072], [60, 1, 0.285, 0, 0.609, 0.049], [90, 1, 0.181, 0, 0.809, 0.03], [120, 1, 0.109, 0, 0.938, 0.016], [160, 1, 0.049, 0, 1, 0.004], [200, 1, 0.018, 0, 1, 0], [250, 1, 0.003, 0, 1, 0], [310, 1, 0, 0, 1, 0], [380, 1, 0, 0, 1, 0]],
    "drop": [[0, 1, -0.7, 0, 0, 0], [30, 1, -0.586, 0, 0.429, 0], [60, 1, -0.367, 0, 0.857, 0], [90, 1, -0.166, 0, 1, 0], [120, 1, -0.029, 0, 1, 0], [160, 1, 0.05, 0, 1, 0], [200, 1, 0.055, 0, 1, 0], [250, 1, 0.026, 0, 1, 0], [310, 1, 0, 0, 1, 0], [380, 1, 0, 0, 1, 0]],
    "blur": [[0, 1.1, 0, 0, 0, 0.34], [30, 1.078, 0, 0, 0.234, 0.275], [60, 1.06, 0, 0, 0.438, 0.218], [90, 1.044, 0, 0, 0.609, 0.167], [120, 1.032, 0, 0, 0.75, 0.122], [160, 1.019, 0, 0, 0.889, 0.074], [200, 1.011, 0, 0, 0.972, 0.038], [250, 1.004, 0, 0, 1, 0.009], [310, 1.001, 0, 0, 1, 0], [380, 1, 0, 0, 1, 0]],
    "slam": [[0, 2.1, 0, 0, 0, 0.12], [30, 1.903, 0, 0, 0.5, 0.08], [60, 1.504, 0, 0, 1, 0.04], [90, 0.96, 0, 0, 1, 0], [120, 0.975, 0, 0, 1, 0], [160, 1.003, 0, 0, 1, 0], [200, 1.01, 0, 0, 1, 0], [250, 1.001, 0, 0, 1, 0], [310, 0.998, 0, 0, 1, 0], [380, 1, 0, 0, 1, 0]],
    "tilt": [[0, 0.7, 0.25, -11, 0, 0], [30, 0.764, 0.154, -9.061, 0.6, 0], [60, 0.883, 0.086, -5.025, 1, 0], [90, 0.984, 0.042, -1.086, 1, 0], [120, 1.037, 0.016, 1.527, 1, 0], [160, 1.046, 0.002, 2.566, 1, 0], [200, 1.022, 0, 1.745, 1, 0], [250, 0.997, 0, 0.185, 1, 0], [310, 0.993, 0, -0.597, 1, 0], [380, 1, 0, 0, 1, 0]],
    "reveal": [[0, 1, 1.12, 0, 1, 0], [30, 1, 0.806, 0, 1, 0], [60, 1, 0.563, 0, 1, 0], [90, 1, 0.38, 0, 1, 0], [120, 1, 0.245, 0, 1, 0], [160, 1, 0.126, 0, 1, 0], [200, 1, 0.056, 0, 1, 0], [250, 1, 0.015, 0, 1, 0], [310, 1, 0.001, 0, 1, 0], [380, 1, 0, 0, 1, 0]],
}
RAMP = 0.08
GAP = 0.26
EXIT = 0.06
CLIP = 0.28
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


def is_key(word, keywords):
    from services.rendering import is_special
    return is_special(word, keywords)


def hero_index(words, keywords):
    """The huge word: the last highlighted one, else the longest (the later one of equals)."""
    best = 0
    for i, w in enumerate(words):
        if len(bare(w["text"])) >= len(bare(words[best]["text"])):
            best = i
    return next((i for i in range(len(words) - 1, -1, -1) if is_key(words[i], keywords)), best)


def tail_of(words, per):
    """Where the marked words begin when they are the last ones and the only ones, or -1. Mirrors tailOf()."""
    at = next((i for i, w in enumerate(words) if w.get("em")), -1)
    return at if at > 0 and len(words) - at <= per and all(w.get("em") for w in words[at:]) else -1


def loose_duo(words, style, keywords):
    return style.get("kineticLayout") == "duo" and keywords == "own" and tail_of(words, max(1, int(number(style.get("maxWordsPerLine"), 3) or 3))) < 0


def picks_of(words, style, keywords):
    """The words inside a line that wear the second font of their template. Mirrors picksOf()."""
    if style.get("kineticLayout") != "mix" and not loose_duo(words, style, keywords):
        return set()
    if keywords != "own":
        return {hero_index(words, keywords)} if words else set()
    return {i for i, w in enumerate(words) if w.get("em")}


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


@lru_cache(maxsize=4096)
def ink(text, path):
    """How far the letters reach above and below the baseline, at font size 1."""
    box = ImageFont.truetype(path, 500).getbbox(text or " ", anchor="ls")
    return max(0.0, -box[1] / 500), max(0.0, box[3] / 500)


def balanced(widths, per, gap=GAP):
    """Mirrors balanced(): rows of at most `per` words, as equally wide as they can be."""
    rows = math.ceil(len(widths) / per)
    if rows > 4:
        return [min(per, len(widths) - i * per) for i in range(rows)]
    best = [None, []]

    def walk(start, left, sizes, total):
        if left == 0:
            if start == len(widths) and (best[0] is None or total < best[0] - 1e-6):
                best[:] = [total, sizes]
            return
        for n in range(min(per, len(widths) - start - (left - 1)), 0, -1):
            wide = sum(widths[start:start + n]) + gap * (n - 1)
            walk(start + n, left - 1, [*sizes, n], total + wide * wide)
    walk(0, rows, [], 0.0)
    return best[1]


def layout(words, style, limit, keywords=None):
    """Mirrors kineticLayout(): rows in em of the caption's font size, what is inside a row in em of the row's own."""
    per = max(1, int(number(style.get("maxWordsPerLine"), 3) or 3))
    line = number(style.get("lineHeight"), 1.05) or 1.05
    spacing = number(style.get("letterSpacing"), 0) / (number(style.get("fontSize"), 28) or 28)

    kind, space = style.get("kineticLayout"), number(style.get("wordGap"), GAP)
    picked = picks_of(words, style, keywords)

    def measured(part, first, role, scale):
        other = [role == "small" or first + i in picked for i in range(len(part))]
        faces = [face_of(style, "small" if o else role) for o in other]
        sizes = [(number(style.get("accentScale"), 1) or 1) if first + i in picked else 1.0 for i in range(len(part))]
        texts = [shown(w, style, "small" if o else role) for w, o in zip(part, other)]
        widths = [(em_width(t, f["path"]) + (0 if o else spacing) * len(t)) * s for t, f, o, s in zip(texts, faces, other, sizes)]
        stands = [(line / 2 + _middle(f["path"])) * s for f, s in zip(faces, sizes)]
        base = max([s for i, s in enumerate(stands) if first + i not in picked] or stands, default=0)  # a larger word does not push its line down
        inks = [ink(t, f["path"]) for t, f in zip(texts, faces)]
        return {"words": part, "texts": texts, "first": first, "role": role, "scale": scale, "faces": faces, "sizes": sizes, "widths": widths, "small": other,
                "base": base, "tops": [base - s for s in stands], "up": max((i[0] * s for i, s in zip(inks, sizes)), default=0), "down": max((i[1] * s for i, s in zip(inks, sizes)), default=0),
                "lefts": [sum(widths[:i]) + space * i for i in range(len(widths))], "width": sum(widths) + space * max(0, len(part) - 1), "y": 0.0, "h": 0.0}

    def chunk(start, stop, role, scale):
        if stop <= start:
            return []
        name, at, out = "base" if role == "one" else role, start, []
        for n in balanced(measured(words[start:stop], start, name, scale)["widths"], 1 if role == "one" else per, space):
            out.append(measured(words[at:at + n], at, name, scale))
            at += n
        return out

    def fit(rows):
        widest = max((r["width"] * r["scale"] for r in rows), default=0)
        for r in rows:
            if widest > limit:
                r["scale"] *= limit / widest
            r["h"] = line * r["scale"]
        return rows

    if not words:
        return [], 0.0, 0.0
    if kind == "one":
        rows = fit(chunk(0, len(words), "one", 1.0))
    elif kind == "duo" and not loose_duo(words, style, keywords):  # the last words on a line of their own in the accent font, tucked under the rest
        from services.rendering import caption_rows
        cut = tail_of(words, per) if keywords == "own" else next(at for _, at, lower in caption_rows(words, {**style, "captionLayout": "duo", "renderer": "dom", "mixBlendMode": "normal"}, keywords) if lower)
        upper, lower = fit(chunk(0, cut, "base", 1.0)), fit([measured(words[cut:], cut, "small", number(style.get("accentScale"), 1) or 1)])[0]
        for i, r in enumerate(upper):
            r["y"] = i * r["h"]
        if upper:
            above = upper[-1]
            lower["y"] = above["y"] + above["base"] * above["scale"] + number(style.get("heroGap"), 0.24) - (lower["base"] - lower["up"]) * lower["scale"]
        rows, top = [*upper, lower], min(0.0, lower["y"])
        for r in rows:
            r["y"] -= top
    elif kind != "hero":
        rows = chunk(0, len(words), "base", 1.0)
        if kind == "stack":  # every row as wide as the widest one, like a poster
            widest = max(r["width"] for r in rows)
            for r in rows:
                r["scale"] = min(number(style.get("heroScale"), 1.8) or 1.8, widest / max(0.01, r["width"]))
        fit(rows)
        for i, r in enumerate(rows):
            # a larger word needs a little more room under the line above it
            r["y"] = rows[i - 1]["y"] + rows[i - 1]["h"] + 0.6 * max(0.0, -min(r["tops"])) * r["scale"] if i else 0.0
    else:
        at = hero_index(words, keywords)
        hero = measured([words[at]], at, "hero", 1.0)
        hero["scale"] = min(number(style.get("heroScale"), 3) or 3, limit / max(0.01, hero["width"]))
        hero["h"] = line * hero["scale"]
        small = number(style.get("accentScale"), 1) or 1
        before, after = fit(chunk(0, at, "small", small)), fit(chunk(at + 1, len(words), "small", small))
        gap = number(style.get("heroGap"), 0.24) * small
        long = max((r["width"] * r["scale"] for r in before), default=0) > 0.62 * hero["width"] * hero["scale"]
        ink_top, ink_end = (hero["base"] - hero["up"]) * hero["scale"], (hero["base"] + hero["down"]) * hero["scale"]
        if before:
            last, cross = before[-1], style.get("heroCross")
            foot = ink_top - gap if cross is None or long else ink_top + (ink_end - ink_top) * float(cross) + last["up"] * last["scale"] / 2
            for i, r in enumerate(before):
                r["y"] = foot - last["base"] * last["scale"] - last["h"] * (len(before) - 1 - i)
        for i, r in enumerate(after):
            r["y"] = ink_end + gap - (after[0]["base"] - after[0]["up"]) * after[0]["scale"] + after[0]["h"] * i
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


def word_state(style, w, cap_start, cap_end, t):
    """Mirrors wordState(). `w`: start, next, row (start, next, last), hero, pick, key, last."""
    since = w["start"] if style.get("reveal") == "word" else cap_start
    grow, drop, turn, seen, blur = sample_motion(style.get("motion"), (t - since) * 1000)
    lit = clamp01((t - w["start"]) / RAMP)
    calm = 0.0 if w["last"] else clamp01((t - w["next"]) / RAMP)
    active = t >= w["start"] and (w["last"] or t < w["next"])
    future, past = number(style.get("futureOpacity"), 1), number(style.get("pastOpacity"), 1)
    emphasis, boxed = style.get("emphasis") or "word", style.get("highlightMode") == "box"
    row_start, row_next, row_last = w["row"]
    return {
        "opacity": seen * (future + (1 - future) * lit) * (1 + (past - 1) * calm) * (clamp01((cap_end - t) / EXIT) if style.get("exit") else 1.0) if t >= since else 0.0,
        "scale": grow * (1 + (number(style.get("activeScale"), 1) - 1) * lit * (1 - calm)),
        "drop": drop, "turn": turn, "blur": blur, "lit": lit, "active": active, "said": t >= w["start"], "past": not w["last"] and t >= w["next"], "boxed": boxed and active,
        "strong": active or (w["key"] and not boxed) if emphasis == "word"
        else t >= row_start and (row_last or t < row_next) if emphasis == "row" else w["hero"] if emphasis == "hero" else w["pick"] if emphasis == "pick" else False,
    }


def rgba(value, usual=(255, 255, 255)):
    from services.rendering import hex_to_rgb
    parts = re.findall(r"[\d.]+", value) if isinstance(value, str) and value.strip().startswith("rgba") else []
    return hex_to_rgb(value, usual), float(parts[3]) if len(parts) > 3 else 1.0


def mix(a, b, p):
    return tuple(round(u + (v - u) * p) for u, v in zip(a, b))


def highlight_steps(style):
    """Mirrors highlightSteps(): a template's extra colours count only while its two ends are unchanged."""
    a, b, steps = style.get("highlightColor") or "#facc15", style.get("highlightColor2"), style.get("highlightSteps")
    if not b:
        return [a]
    return steps if isinstance(steps, list) and len(steps) > 2 and steps[0] == a and steps[-1] == b else [a, b]


def studio_shadow(style):
    """Mirrors studioShadow(): a crisp dark edge, a soft one close by, a wide shade. (down, blur, opacity) in design px."""
    wide, o = number(style.get("shadowBlur"), 18), number(style.get("shadowOpacity"), 1)
    return [(0.05 * wide, 0.07 * wide, 0.5 * o), (0.12 * wide, 0.36 * wide, 0.4 * o), (0.2 * wide, wide, 0.34 * o)]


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
    from services.rendering import OWN, TAMIL_FONTS, caption_words, keys_of, max_width, plain_emphasis, transition_plan

    k = (vid_h / 520.0) if vid_h >= vid_w else (vid_w / 640.0)  # one design pixel, in pixels of the video
    em = number(style.get("fontSize"), 28) * k
    line = number(style.get("lineHeight"), 1.05) or 1.05
    position = style.get("position", "bottom")
    mid_x = vid_w * number(style.get("xPercent"), 50) / 100
    mid_y = vid_h * number(style.get("yPercent"), 15 if position == "top" else 50 if position == "center" else 82) / 100
    flip = -1 if style.get("flipH") else 1
    heroic, single = style.get("kineticLayout") in ("hero", "duo"), style.get("kineticLayout") == "one"
    plan = transition_plan(style.get("transition") or "None")
    stroke = number(style.get("strokeWidth"), 0) * k / 2
    kind, sh_blur, sh_dist = style.get("shadowType", "cinematic"), number(style.get("shadowBlur"), 14) * k, number(style.get("shadowDistance"), 4) * k
    sh_op, sh_col = number(style.get("shadowOpacity"), 0.9), rgba(style.get("shadowColor") or "#000000", (0, 0, 0))[0]
    # the same passes as buildShadowFilter(): (right, down, blur, opacity)
    shadows = {"none": [], "block": [], "hard": [(sh_dist, sh_dist, 0, sh_op)],
               "glow": [(0, 0, sh_blur, sh_op), (0, 0, sh_blur * 1.9, sh_op * 0.65)]}.get(
        kind, [(0, sh_dist, sh_blur, sh_op), (0, sh_dist * 1.5, sh_blur * 1.6, sh_op * 0.6)])
    if kind == "studio":
        shadows = [(0, d * k, b * k, o) for d, b, o in studio_shadow(style)]
    glow_size, bevel = number(style.get("glowSize"), 0) * k, number(style.get("bevel"), 0)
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
        keywords = keys_of(c)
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
                if style.get("cardShadow"):
                    event(0, round(a * 100), round(b * 100), f"\\an5\\bord0\\shad0\\1c&H000000&\\move({mid_x:.1f},{mid_y + d0 + 4 * k:.1f},{mid_x:.1f},{mid_y + d1 + 4 * k:.1f})\\blur{10 * k * BLUR:.1f}\\alpha&H{round(255 * (1 - o0 * 0.38)):02X}&"
                          f"\\t(0,{ms},\\alpha&H{round(255 * (1 - o1 * 0.38)):02X}&)\\p1", rounded(wide * em + 3.2 * pad, high * em + 2 * pad, number(style.get("bgRadius"), 12) * k))
                event(0, round(a * 100), round(b * 100),
                      f"\\an5\\bord0\\shad0\\1c{ass_colour(back)}\\move({mid_x:.1f},{mid_y + d0:.1f},{mid_x:.1f},{mid_y + d1:.1f})\\fscx{s0 * 100:.1f}\\fscy{s0 * 100:.1f}"
                      f"\\alpha&H{round(255 * (1 - o0 * back_alpha)):02X}&\\t(0,{ms},\\fscx{s1 * 100:.1f}\\fscy{s1 * 100:.1f}\\alpha&H{round(255 * (1 - o1 * back_alpha)):02X}&)\\p1",
                      rounded(wide * em + 3.2 * pad, high * em + 2 * pad, number(style.get("bgRadius"), 12) * k))

        for r in rows:
            row_size = r["scale"] * em
            stop = r["first"] + len(r["words"])
            row_times = (cap_start if r["first"] == 0 else times[r["first"]][0], times[stop - 1][1], stop == len(words))
            align = {"left": -1, "right": 1}.get(style.get("textAlign"), 0)
            row_left = -r["width"] * row_size / 2 + align * (wide * em - r["width"] * row_size) / 2
            row_top = (r["y"] - high / 2) * em
            base = 20 if heroic and r["role"] == "small" else 1
            for j, word in enumerate(r["words"]):
                i, text, face = r["first"] + j, r["texts"][j], r["faces"][j]
                size, small = row_size * r["sizes"][j], r["small"][j]
                info = {"start": times[i][0], "next": times[i][1], "row": row_times, "hero": r["role"] == "hero", "pick": small, "key": is_key(word, keywords), "last": i == len(words) - 1}
                wide_px = r["widths"][j] * row_size
                look = word.get("look") or {"dx": 0.0, "dy": 0.0, "size": 1.0, "rot": 0.0, "font": None}
                # Emphasised, in a template without a second font or a huge word: the colour, light or box it lights words up with, all the time
                chosen = keywords == OWN and is_key(word, keywords) and not small and r["role"] != "hero"
                f, own_w = face, wide_px
                if look["font"] and (look["font"] in TAMIL_FONTS or not TAMIL.search(text)):
                    f = resolve_face(look["font"], style.get("fontWeight"), False)
                    own_w = em_width(text, f["path"]) * size
                spacing = 0.0 if small else number(style.get("letterSpacing"), 0) * k * r["scale"]
                home_x, home_y = row_left + r["lefts"][j] * row_size + wide_px / 2, row_top + r["tops"][j] * row_size + line * size / 2
                nudge = _middle(f["path"]) * size - (f["win_asc"] - f["win_desc"]) * size / f["upem"] / 2
                since = info["start"] if style.get("reveal") == "word" else cap_start
                marks = {cap_start, cap_end, info["start"], info["start"] + RAMP, info["next"], info["next"] + RAMP, row_times[0], row_times[1], cap_start + plan["seconds"], cap_end - EXIT}
                marks |= {since + key[0] / 1000 for key in MOTIONS.get(style.get("motion")) or MOTIONS["none"]}
                begin, finish = (cap_start if i == 0 else info["start"], info["next"]) if single else (cap_start, cap_end)
                cuts = sorted({round(m * 100) for m in marks if begin <= m <= finish} | {round(begin * 100), round(finish * 100)})
                spans = []
                for a, b in zip(cuts, cuts[1:]):
                    ends = [{**word_state(style, info, cap_start, cap_end, t), "block": block_state(t, cap_start)} for t in (a / 100 + 1e-4, b / 100 - 1e-4)]
                    if chosen:
                        ends = [{**e, "strong": True, **({"boxed": True, "lit": 1} if style.get("highlightMode") == "box" else {})} for e in ends]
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
                        poses.append({"x": mid_x + flip * x * grow, "y": mid_y + y * grow + slide, "scale": scale * grow, "turn": turn * flip, "seen": e["opacity"] * seen, "lit": e["lit"], "blur": e["blur"] * size * scale})
                    p, q = poses
                    font = (f"\\fn{f['ass_family']}\\fs{size * f['size_ratio']:.1f}\\b{1 if f['bold'] else 0}\\i{1 if f['italic'] else 0}\\fsp{spacing:.2f}"
                            + ("\\fry180" if flip < 0 else "") + (f"\\fax{SHEAR}" if f["synth_italic"] else ""))

                    def put(layer, colour, dx=0.0, dy=0.0, blur=0.0, strength=1.0, border=0.0, clip=None, shape=None, off=nudge, look_font=font, ends=None):
                        a0, b0 = ends or (p, q)
                        if blur > 0.07 * size and not rest and not ends:
                            # Soft layers grow and turn in small steps, which nobody can see: LibASS then draws each of them once, not for every frame
                            step = {"scale": round((p["scale"] + q["scale"]) * 12.5) / 25, "turn": math.radians(round(math.degrees(p["turn"] + q["turn"]) / 2)), "blur": 0.0}
                            a0, b0 = {**p, **step}, {**q, **step}

                        if border and max(p["blur"], q["blur"]) > 0.5:
                            border = 0.0  # LibASS blurs an outline but not what is inside it: leave it off while the word is out of focus

                        def at(o):
                            return o["x"] - math.sin(o["turn"]) * off * o["scale"] + dx, o["y"] + math.cos(o["turn"]) * off * o["scale"] + dy

                        def pose(o):
                            soft = min(100.0, math.hypot(blur, o["blur"]) * BLUR)
                            return (f"\\fscx{o['scale'] * 100:.1f}\\fscy{o['scale'] * 100:.1f}\\frz{-math.degrees(o['turn']):.2f}"
                                    f"\\alpha&H{round(255 * (1 - clamp01(o['seen'] * strength))):02X}&\\blur{soft:.1f}")
                        (x0, y0), (x1, y1) = at(a0), at(b0)
                        where = f"\\pos({x0:.1f},{y0:.1f})" if rest else f"\\move({x0:.1f},{y0:.1f},{x1:.1f},{y1:.1f})"
                        change = "" if rest or pose(a0) == pose(b0) else f"\\t(0,{ms},{pose(b0)})"
                        event(layer, a, b, f"\\an5\\q2{where}{look_font}\\bord{border:.1f}\\shad0\\1c{colour}\\3c{colour}{pose(a0)}{change}{veil if clip is None else clip}" + ("\\p1" if shape else ""), shape or text)

                    veil = ""
                    if style.get("motion") == "reveal" and not word.get("look") and max(e["drop"] for e in ends) > 0.001:
                        veil = f"\\clip(0,0,{vid_w},{round(mid_y + home_y + (_middle(face['path']) + CLIP) * size)})"  # comes up from behind an edge
                    edge = 0.0 if now["boxed"] else stroke
                    for n, (dx, dy, blur, strength) in enumerate(shadows):
                        put(base + n, ass_colour(sh_col), dx, dy, blur, strength, edge)
                    if now["strong"] and glow_size and not now["boxed"]:
                        tint = ass_colour(rgba(style.get("glowColor") or style.get("highlightColor") or "#facc15")[0])
                        for dx, dy, blur, strength in shadows[-1:]:  # on the page the light itself casts the wide shade too
                            put(base + 1, ass_colour(sh_col), dx, dy, math.hypot(glow_size * 1.5, blur * 0.5), strength * 1.3)
                        put(base + 2, tint, 0, 0, glow_size * 2, 0.55)
                        put(base + 3, tint, 0, 0, glow_size, 0.9)
                    if now["boxed"]:
                        box = rounded(own_w + 0.34 * size, (line + 0.06) * size, number(style.get("bgRadius"), 8) * k)
                        for n, (dx, dy, blur, strength) in enumerate(shadows):
                            put(base + n, ass_colour(sh_col), dx, dy, blur, strength, look_font="", off=0.0, shape=box)
                        fill, lip = rgba(style.get("highlightBg") or "#facc15")[0], number(style.get("boxEdge"), 0) * size
                        snap = ({**p, "scale": p["scale"] * (0.8 + 0.2 * p["lit"])}, {**q, "scale": q["scale"] * (0.8 + 0.2 * q["lit"])})
                        if lip > 0:
                            put(base + 3, ass_colour(mix(fill, (0, 0, 0), 0.35)), 0, lip, look_font="", off=0.0, shape=box, ends=snap)
                        put(base + 4, ass_colour(fill), look_font="", off=0.0, shape=box, ends=snap)
                        put(base + 7, ass_colour(rgba(style.get("highlightTextColor") or "#0b0b0b")[0]))
                        continue
                    if style.get("highlightMode") == "underline" and now["active"] and q["lit"] > 0.01:
                        # a bar that grows from the left, drawn as a shape anchored in its middle
                        bar, reach_l = [], max(0.02, own_w)
                        for o in (p, q):
                            left = -own_w / 2 * (1 - o["lit"]) * o["scale"]
                            bar.append((o["x"] + flip * math.cos(o["turn"]) * left, o["y"] + math.sin(o["turn"]) * left * flip, max(0.5, o["scale"] * o["lit"] * 100)))
                        down = (_middle(f["path"]) + 0.19) * size
                        tint = ass_colour(rgba(style.get("highlightBg") or style.get("highlightColor") or "#facc15")[0])
                        (x0, y0, w0), (x1, y1, w1) = bar
                        sx, sy = -math.sin(p["turn"]) * down * p["scale"], math.cos(p["turn"]) * down * p["scale"]
                        event(base + 5, a, b, f"\\an5\\move({x0 + sx:.1f},{y0 + sy:.1f},{x1 + sx:.1f},{y1 + sy:.1f})\\bord0\\shad0\\1c{tint}\\fscx{w0:.1f}\\fscy{p['scale'] * 100:.1f}\\frz{-math.degrees(p['turn']):.2f}"
                              f"\\alpha&H{round(255 * (1 - clamp01(p['seen']))):02X}&\\t(0,{ms},\\fscx{w1:.1f}\\alpha&H{round(255 * (1 - clamp01(q['seen']))):02X}&)\\p1", rounded(reach_l, 0.12 * size, 0.06 * size))
                    if kind == "block" and sh_dist > 0:
                        for n in range(BLOCK_STEPS, 0, -1):
                            put(base + 5, ass_colour(sh_col), sh_dist * 0.6 * n / BLOCK_STEPS, sh_dist * n / BLOCK_STEPS, 0, 1, edge)
                    if edge > 0:
                        put(base + 6, ass_colour(rgba(style.get("strokeColor") or "#000000", (0, 0, 0))[0]), border=edge)

                    if now["strong"]:
                        hot = plain_emphasis(style) if chosen else None
                        steps = highlight_steps(style) if not chosen or hot == (style.get("highlightColor") or "#facc15") else [hot]
                    else:
                        first = style["futureColor"] if not now["said"] and style.get("futureColor") else style["pastColor"] if now["past"] and style.get("pastColor") else (style.get("accentColor") if small else None) or style.get("color") or white
                        steps = [first, *([style["color2"]] if style.get("color2") and not small else [])]
                    steps = [rgba(c)[0] for c in steps]
                    if bevel > 0:  # a dark lower edge and a light upper one
                        put(base + 6, ass_colour(mix(steps[-1], (0, 0, 0), 0.45)), 0, bevel * size)
                        put(base + 6, ass_colour(mix(steps[0], (255, 255, 255), 0.75)), 0, -bevel * size)
                    if len(steps) < 2:
                        put(base + 7, ass_colour(steps[0]))
                        continue
                    across = style.get("gradientDir") == "x"
                    s = (p["scale"] + q["scale"]) / 2
                    cx, cy, turn = (p["x"] + q["x"]) / 2, (p["y"] + q["y"]) / 2, (p["turn"] + q["turn"]) / 2
                    if across:
                        from_, to = (-own_w / 2 - r["lefts"][j] * row_size) * s, (-own_w / 2 + (r["width"] - r["lefts"][j]) * row_size) * s
                        low, top = -own_w / 2 * s, own_w / 2 * s
                    else:
                        # over the letters, not over the empty space around them
                        foot, hero = _middle(f["path"]), r["role"] == "hero"
                        from_, to = (foot - (r["up"] if hero else 0.74)) * size * s, (foot + (min(r["down"], 0.1) if hero else 0.02)) * size * s
                        low, top = from_, to
                    still = abs(p["scale"] - q["scale"]) < 0.02 and math.hypot(p["x"] - q["x"], p["y"] - q["y"]) < 0.03 * size  # nobody sees the steps in a word that flies
                    soft = max(p["blur"], q["blur"]) > 0.02 * size  # every strip is blurred on its own, which takes long
                    bands = max(4, min(9 if soft else 64 if still else 20, round((top - low) / 5)))
                    far = 2 * max(vid_w, vid_h)
                    reach = (own_w / 2 + size) * s, 1.3 * size * s  # slanted masks cost memory: just large enough for the word
                    edges = [low + (top - low) * n / bands for n in range(bands + 1)]
                    straight = abs(turn) < 0.006
                    for n in range(bands):
                        middle = clamp01(((edges[n] + edges[n + 1]) / 2 - from_) / max(1e-6, to - from_))
                        at = min(len(steps) - 2, int(middle * (len(steps) - 1)))
                        colour = ass_colour(mix(steps[at], steps[at + 1], middle * (len(steps) - 1) - at))
                        e0, e1 = -far if n == 0 else edges[n], far if n == bands - 1 else edges[n + 1] + (0 if straight else 1.2)  # slanted edges are soft: overlap them
                        if straight:  # even pixels, so that neighbouring strips meet without a seam: video keeps colour for pairs of rows
                            if across and flip < 0:
                                e0, e1 = -e1, -e0
                            lo, hi = (2 * round(((cx if across else cy) + e) / 2) for e in (e0, e1))
                            lo, hi = max(0, lo), min(vid_w if across else vid_h, hi)
                            if hi <= lo:
                                continue
                            floor = int(veil[6:-1].split(",")[3]) if veil else vid_h
                            if not across and lo >= floor:
                                continue
                            clip = f"\\clip({lo},0,{hi},{floor})" if across else f"\\clip(0,{lo},{vid_w},{min(hi, floor)})"
                        else:
                            e0, e1 = (max(-reach[0], e0), min(reach[0], e1)) if across else (max(-reach[1], e0), min(reach[1], e1))
                            corners = [(e0, -reach[1]), (e1, -reach[1]), (e1, reach[1]), (e0, reach[1])] if across else [(-reach[0], e0), (reach[0], e0), (reach[0], e1), (-reach[0], e1)]
                            spun = [(cx + flip * u * math.cos(turn) - v * math.sin(turn), cy + flip * u * math.sin(turn) + v * math.cos(turn)) for u, v in corners]
                            clip = "\\clip(4,m " + " l ".join(f"{round(x * 8)} {round(y * 8)}" for x, y in spun) + ")"
                        put(base + 7, colour, clip=clip)

    head = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {vid_w}", f"PlayResY: {vid_h}", "ScaledBorderAndShadow: yes", "WrapStyle: 2", "", "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
            "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            "Style: K,Montserrat,40,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1", "", "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    return "\n".join([*head, *out])
