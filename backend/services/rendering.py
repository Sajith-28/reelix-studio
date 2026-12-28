"""
REELIX — Video Export Rendering Service

Two engines share one style contract with the browser preview:
  * LibASS burn-in for standard templates.
  * A frame-by-frame compositor for `mix-blend-mode: difference`, which FFmpeg's
    ASS renderer cannot express.
"""

import math
import os
import re
import subprocess
import tempfile
import uuid
from functools import partial

from PIL import Image, ImageDraw, ImageFont

from services import host, stop
from services.audio import get_ffmpeg_bin, get_video_info
from services import kinetic, lanes
from services.fonts import read_face, resolve_face

TRANSITION_SECONDS = 0.18
SLIDE_UP_PIXELS = 22.0
# The preview caption box is capped at 85% of the frame width; both export
# engines wrap / fit to the same limit so line breaks land where the editor showed them.
CAPTION_MAX_WIDTH = 0.85
# Families without a real italic face are sheared, like the browser's synthetic
# oblique (Skia skews by exactly 1/4).
ITALIC_SHEAR = 0.25
# Everything that is not part of a word. Tamil vowel signs are combining marks, which \w misses.
NON_WORD = r"[^\w\u0B80-\u0BFF]"
TAMIL_FONTS = ("Anek Tamil", "Catamaran", "Baloo Thambi 2")

# Entry transitions, exactly as the preview overlay animates them (VideoPreview.jsx):
# opacity ramps when `fade`, the block rises SLIDE_UP_PIXELS when `slide`, and
# `scale_from` → 1.0 about the block centre for the kinetic pops.
TRANSITIONS = {
    "Fade In + Slide Up": {"fade": True, "slide": True, "scale_from": 1.0, "seconds": 0.18},
    "Slide Up": {"fade": False, "slide": True, "scale_from": 1.0, "seconds": 0.18},
    "Fade In": {"fade": True, "slide": False, "scale_from": 1.0, "seconds": 0.18},
    "Pop Up": {"fade": True, "slide": False, "scale_from": 0.7, "seconds": 0.18},
    "Zoom Kinetic": {"fade": True, "slide": False, "scale_from": 0.6, "seconds": 0.22},
    "None": {"fade": False, "slide": False, "scale_from": 1.0, "seconds": 0.0},
}


def transition_plan(transition):
    """Resolves a `transition` style value into what each engine must animate."""
    plan = dict(TRANSITIONS.get(transition or "Fade In + Slide Up") or TRANSITIONS["None"])
    plan["pops"] = plan["scale_from"] < 1.0
    plan["animates"] = plan["fade"] or plan["slide"] or plan["pops"]
    return plan


def entry_motion_tags(plan, pos_x, pos_y, slide_start_y, flip_tag, first_segment):
    r"""
    ASS override tags positioning a caption line and, on the caption's first
    karaoke segment, playing its entry transition: \fad for the fade, \move
    for the rise and an \fscx/\fscy \t() ramp for the kinetic pops.
    """
    # \q2: never wrap — lines are fitted to the caption box up front (fit_shrink),
    # exactly like the preview's nowrap rows.
    if not first_segment or not plan["animates"]:
        return f"\\an5\\q2\\pos({pos_x},{pos_y}){flip_tag}"
    ms = int(round(plan["seconds"] * 1000))
    tag = "\\an5\\q2"
    if plan["slide"]:
        tag += f"\\move({pos_x},{slide_start_y},{pos_x},{pos_y},0,{ms})"
    else:
        tag += f"\\pos({pos_x},{pos_y})"
    if plan["fade"]:
        tag += f"\\fad({ms},0)"
    if plan["pops"]:
        start = int(round(plan["scale_from"] * 100))
        tag += f"\\fscx{start}\\fscy{start}\\t(0,{ms},\\fscx100\\fscy100)"
    return tag + flip_tag


def scale_ramp_tags(plan, target_pct, first_segment):
    r"""
    \fscx/\fscy tags for a word run whose resting scale is `target_pct`. While
    a pop plays, the run starts at scale_from × target and ramps up with the
    block so the karaoke pop and the entry pop compose instead of fighting.
    """
    if first_segment and plan["pops"]:
        ms = int(round(plan["seconds"] * 1000))
        start = int(round(plan["scale_from"] * target_pct))
        return f"\\fscx{start}\\fscy{start}\\t(0,{ms},\\fscx{target_pct}\\fscy{target_pct})"
    if target_pct == 100:
        return "\\fscx100\\fscy100"
    return f"\\fscx{target_pct}\\fscy{target_pct}"


def _ttf_info(path: str) -> dict:
    """Face metrics for LibASS sizing (kept for callers of the old helper)."""
    return read_face(path)


def style_face(style: dict, family_key: str = "fontFamily") -> dict:
    """The font file a style renders with: family + fontWeight + italic → face."""
    return resolve_face(style.get(family_key) or "Montserrat", style.get("fontWeight"), bool(style.get("italic")))


def resolve_font_path(font_name: str, weight=None, italic=False) -> str:
    """Path of the best matching file in backend/fonts (nearest weight, real italic if any)."""
    return resolve_face(font_name, weight, italic)["path"]


def get_ass_font_name(font_name: str, weight=None, italic=False) -> str:
    """The family name LibASS matches for this face (name ID 1, e.g. 'Poppins Black')."""
    return resolve_face(font_name, weight, italic)["ass_family"]


def hex_to_ass_color(hex_str: str, alpha: str = "00") -> str:
    """Converts CSS hex color (#RRGGBB) to ASS color format &HAABBGGRR."""
    hex_clean = (hex_str or "").lstrip("#")
    if len(hex_clean) == 6:
        r, g, b = hex_clean[0:2], hex_clean[2:4], hex_clean[4:6]
    else:
        r, g, b = "FF", "FF", "FF"
    return f"&H{alpha}{b}{g}{r}"


def hex_to_rgb(hex_str: str, default=(255, 255, 255)):
    """Parses '#RRGGBB' / 'rgba(r,g,b,a)' into an (R, G, B) tuple."""
    if not isinstance(hex_str, str):
        return default
    s = hex_str.strip()
    if s.startswith("rgb"):
        nums = re.findall(r"[\d.]+", s)
        if len(nums) >= 3:
            return tuple(max(0, min(255, int(float(n)))) for n in nums[:3])
        return default
    s = s.lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        return default
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return default


# ─────────────────────────── Shared text shaping ───────────────────────────

def transform_text(text: str, mode: str) -> str:
    """Mirrors the CSS `text-transform` applied in the browser preview."""
    t = text or ""
    if mode == "lowercase":
        return t.lower()
    if mode == "capitalize":
        return re.sub(r"(^|\s)([^\w]*)([^\W\d_])", lambda m: m[1] + m[2] + m[3].upper(), t)
    if mode == "none":
        return t
    return t.upper()


def word_look(word):
    """
    {dx, dy, size, rot, font} of a word the editor moved or restyled on its own, or None when it stands where the line puts it.
    dx and dy are shares of the video's width and height, away from its place in the line. Mirrors lookOf() in captionText.js.
    """
    q = word.get("look") if isinstance(word, dict) else None
    if not isinstance(q, dict):
        return None

    def num(key, usual, lo, hi):
        try:
            return max(lo, min(hi, float(q[key])))
        except (KeyError, TypeError, ValueError):
            return usual
    out = {"dx": num("dx", 0.0, -1.5, 1.5), "dy": num("dy", 0.0, -1.5, 1.5), "size": num("size", 1.0, 0.2, 5.0), "rot": num("rot", 0.0, -360.0, 360.0),
           "font": q.get("font") if isinstance(q.get("font"), str) else None}
    return out if out["font"] or (out["dx"], out["dy"], out["size"], out["rot"]) != (0.0, 0.0, 1.0, 0.0) else None


def _apart(a, b):
    return sum((p - q) ** 2 for p, q in zip(hex_to_rgb(a, (255, 255, 255)), hex_to_rgb(b, (255, 255, 255)))) ** 0.5


def plain_emphasis(style, text=None):
    """The colour of an emphasised word in a template whose highlight cannot be told from its other words. Mirrors plainEmphasis()."""
    text = text or style.get("color") or "#ffffff"
    return next((c for c in (style.get("highlightColor") or "#facc15", "#ffc53d", "#2ee6c9") if _apart(c, text) > 95), "#ff3d7f")


OWN = "own"


def keys_of(caption):
    """The highlighted words by name, or OWN once the editor chose them: then the words marked `em` count. Mirrors keysOf()."""
    if caption.get("chosen") or any(isinstance(w, dict) and w.get("em") for w in caption.get("words") or []):
        return OWN
    return caption.get("keywords") or []


def caption_words(caption: dict, style: dict) -> list:
    """
    Returns the caption's words as [{text, start, end}], preferring Whisper word
    timings so the export highlights the same word the preview does.
    """
    transform = style.get("textTransform", "uppercase")
    raw_words = caption.get("words")
    out = []

    if isinstance(raw_words, list) and raw_words:
        for w in raw_words:
            if isinstance(w, dict):
                text = (w.get("word") or w.get("text") or "").strip()
                start, end = w.get("start"), w.get("end")
            else:
                text, start, end = str(w).strip(), None, None
            if text:
                out.append({"text": transform_text(text, transform), "start": start, "end": end,
                            **({"look": look} if (look := word_look(w)) else {}), **({"em": True} if isinstance(w, dict) and w.get("em") is True else {})})

    if not out:
        source = (caption.get("translated_text") or caption.get("source_text") or "").strip()
        out = [{"text": transform_text(w, transform), "start": None, "end": None}
               for w in source.split() if w]
    return out


def wrap_into_lines(words: list, max_per_line) -> list:
    """Chunks words into fixed-width rows, matching groupWordsIntoLines() in the UI."""
    try:
        per = max(1, int(max_per_line))
    except (TypeError, ValueError):
        per = 3
    return [words[i:i + per] for i in range(0, len(words), per)] or [[]]


def is_duo(style: dict) -> bool:
    """Two-line captions belong to the ordinary renderer; blend modes and Negative Text keep their own layout."""
    return style.get("captionLayout") == "duo" and style.get("renderer") != "negative" and \
        (style.get("mixBlendMode") or "normal") == "normal"


def caption_rows(words: list, style: dict, keywords=None) -> list:
    """
    [(row of words, index of its first word, lower)]. In a "duo" caption the lower row starts at the highlighted word,
    else it holds the last word (two when that one is tiny). Mirrors captionRows() in captionStyle.js.
    """
    per = max(1, int(style.get("maxWordsPerLine", 3) or 3))

    def chunk(part):
        return [(row, i * per, False) for i, row in enumerate(wrap_into_lines(part, per))]

    if not is_duo(style) or not words:
        return chunk(words)
    n = len(words)

    def size(start):
        return sum(len(re.sub(NON_WORD, "", w["text"])) for w in words[start:])

    cut = n - 1
    if per > 1 and cut > 1 and size(cut) < 4:
        cut -= 1
    for i in range(n - 1, 0, -1):
        if is_special(words[i], keywords):
            if n - i <= per and size(i) <= 16:
                cut = i
            break
    return (chunk(words[:cut]) if cut else []) + [(words[cut:], cut, True)]


def lower_face(style: dict) -> dict:
    """The font of the lower line of a "duo" caption."""
    accent = style.get("accentFontFamily")
    return resolve_face(accent or style.get("fontFamily") or "Montserrat", 900,
                        bool(style.get("italic") or (accent and style.get("accentItalic"))))


def fit_shrink(words, style, font, em_px, limit_px, keywords=None) -> float:
    """
    Shrink factor (≤ 1) that fits the widest caption line inside `limit_px`.
    Mirrors fitFontSize() in captionStyle.js: word widths from the font, a
    0.26em gap between words, letter-spacing after every character.
    """
    # letterSpacing is a design px value; em_px / fontSize is the design → video px scale.
    spacing = float(style.get("letterSpacing", 0) or 0) * (em_px / max(1.0, float(style.get("fontSize", 32) or 32)))
    draw = ImageDraw.Draw(Image.new("L", (1, 1)))
    widest = 0.0
    for line, _, lower in caption_rows(words, style, keywords):
        k = float(style.get("accentScale") or 1.0) if lower else 1.0
        own = ImageFont.truetype(lower_face(style)["path"], max(1, int(round(em_px * k)))) if lower else font
        width = sum(draw.textlength(w["text"], font=own) + (0 if lower else spacing) * len(w["text"]) for w in line)
        width += 0.26 * em_px * k * max(0, len(line) - 1)
        widest = max(widest, width)
    if widest <= limit_px or widest <= 0:
        return 1.0
    return max(0.2, limit_px / widest)


def max_width(style) -> float:
    """Share of the frame width a caption may fill (roto headlines use more than the default)."""
    return float(style.get("maxWidth") or CAPTION_MAX_WIDTH)


def is_special(word: dict, keywords) -> bool:
    """Whether a word has the special look of its template. Mirrors isSpecial()."""
    return bool(word.get("em")) if keywords == OWN else is_keyword(word["text"], keywords)


def is_keyword(word_text: str, keywords) -> bool:
    """Word-boundary safe keyword match (so 'IT' never matches inside 'WITH')."""
    if not keywords:
        return False
    clean = re.sub(NON_WORD, "", word_text).lower()
    if not clean:
        return False
    return any(isinstance(k, str) and re.sub(NON_WORD, "", k).lower() == clean for k in keywords)


def highlight_segments(caption: dict, words: list, style: dict, fps: float) -> list:
    """
    Splits a caption into render segments — one per highlight state.

    With karaoke on and word timings present this yields a segment per spoken
    word, so the burned-in video tracks the voice exactly like the preview.
    """
    start_f = int(round(float(caption.get("start", 0.0)) * fps))
    end_f = int(round(float(caption.get("end", 0.0)) * fps))
    if end_f <= start_f:
        end_f = start_f + 1

    timed = [
        i for i, w in enumerate(words)
        if isinstance(w.get("start"), (int, float)) and isinstance(w.get("end"), (int, float))
    ]
    if not style.get("karaoke", True) or not timed:
        return [{"start_frame": start_f, "end_frame": end_f, "active": -1}]

    segments = []
    cursor = start_f
    for i in timed:
        w_start = max(start_f, int(round(float(words[i]["start"]) * fps)))
        w_end = min(end_f, int(round(float(words[i]["end"]) * fps)))
        if w_end <= w_start:
            continue
        if w_start > cursor:
            segments.append({"start_frame": cursor, "end_frame": w_start, "active": -1})
        segments.append({"start_frame": w_start, "end_frame": w_end, "active": i})
        cursor = w_end
    if cursor < end_f:
        segments.append({"start_frame": cursor, "end_frame": end_f, "active": -1})

    return segments or [{"start_frame": start_f, "end_frame": end_f, "active": -1}]


# ───────────────────── Difference-blend pixel compositor ─────────────────────

SUPERSAMPLE = 2


def _run_width(draw, text, font, spacing):
    if spacing <= 0:
        return draw.textlength(text, font=font)
    return sum(draw.textlength(ch, font=font) for ch in text) + spacing * len(text)


def _draw_run(draw, x, baseline, text, font, spacing, fill, stroke_width=0, stroke_fill=None):
    """Draws a text run on the baseline, expanding per-character when letter-spaced."""
    kw = {"font": font, "fill": fill, "anchor": "ls"}
    if stroke_width > 0:
        kw["stroke_width"] = stroke_width
        kw["stroke_fill"] = stroke_fill
    if spacing <= 0:
        draw.text((x, baseline), text, **kw)
        return
    cx = x
    for ch in text:
        draw.text((cx, baseline), ch, **kw)
        cx += draw.textlength(ch, font=font) + spacing


def _build_caption_layer(words, active_idx, keywords, style, font, scale, max_width=None):
    """
    Rasterises one caption state into a tight RGBA tile.

    Returns (rgb uint8, alpha float32, width, height) where `rgb` is the true
    (un-premultiplied) source colour of each pixel and `alpha` its coverage —
    exactly the two terms CSS needs for `difference` compositing.
    """
    from PIL import Image, ImageDraw, ImageFilter
    import numpy as np

    S = SUPERSAMPLE
    spacing = float(style.get("letterSpacing", 0) or 0) * scale * S
    line_height_mult = float(style.get("lineHeight", 1.05) or 1.05)
    stroke_w = int(round(float(style.get("strokeWidth", 0) or 0) * scale * 0.5 * S))
    highlight_mode = style.get("highlightMode", "color")
    use_karaoke = style.get("karaoke", True)

    fill_rgb = hex_to_rgb(style.get("color", "#ffffff"))
    stroke_rgb = hex_to_rgb(style.get("strokeColor", "#000000"), (0, 0, 0))
    hi_rgb = hex_to_rgb(style.get("highlightColor", "#facc15"), (250, 204, 21))
    box_rgb = hex_to_rgb(style.get("highlightBg", "#facc15"), (250, 204, 21))
    box_text_rgb = hex_to_rgb(style.get("highlightTextColor", "#0b0b0b"), (11, 11, 11))

    lines = wrap_into_lines(words, style.get("maxWordsPerLine", 3))
    per = max(1, int(style.get("maxWordsPerLine", 3) or 3))

    scratch = ImageDraw.Draw(Image.new("L", (1, 1)))
    ascent, descent = font.getmetrics()
    # CSS line box: lineHeight multiplies the em square, and the leftover leading
    # is split above and below the font's own ascent/descent.
    line_step = line_height_mult * font.size
    half_leading = (line_step - (ascent + descent)) / 2.0
    space_w = scratch.textlength(" ", font=font) + spacing

    # A font pairing gives the emphasised word a second family. CSS keeps mixed
    # families on the primary font's baseline, so only the glyphs change here —
    # never the baseline grid.
    accent_font = font
    accent_name = style.get("accentFontFamily")
    if accent_name and accent_name != style.get("fontFamily"):
        accent_font = ImageFont.truetype(resolve_font_path(accent_name, style.get("fontWeight")), font.size)

    active_scale = float(style.get("activeScale", 1.14) or 1.0) if use_karaoke else 1.0

    # Emphasis picks the colour AND the family, so resolve it before measuring.
    marks = []
    for li, line in enumerate(lines):
        row = []
        for wi, word in enumerate(line):
            is_active = use_karaoke and (li * per + wi) == active_idx
            emphasised = is_active or is_special(word, keywords)
            row.append({
                "text": word["text"],
                "active": is_active,
                "emphasised": emphasised,
                "base_font": accent_font if emphasised else font,
            })
        marks.append(row)

    measured = []
    for row in marks:
        widths = [_run_width(scratch, m["text"], m["base_font"], spacing) for m in row]
        measured.append({"widths": widths, "total": sum(widths) + space_w * max(0, len(row) - 1)})

    block_w = max([m["total"] for m in measured] or [1])

    # Shrink-to-fit: a line wider than the caption box (85% of the frame) scales
    # the whole tile down instead of running off the edge of the video.
    if max_width and block_w > max_width:
        shrink = max_width / block_w
        smaller = font.font_variant(size=max(8, int(round(font.size * shrink))))
        if smaller.size < font.size:
            fitted = {**style, "letterSpacing": float(style.get("letterSpacing", 0) or 0) * shrink}
            return _build_caption_layer(words, active_idx, keywords, fitted, smaller, scale, None)
    block_h = line_step * len(lines)

    # Padding absorbs stroke, the highlight box and any active-word upscale.
    grow = max(active_scale, 1.0)
    pad = int(round(stroke_w * 2 + line_step * 0.35 * grow + 8 * S))
    if style.get("italic"):
        pad += int(round(ITALIC_SHEAR * block_h))
    # Keep the canvas a clean multiple of S so the downscale is an exact box average.
    canvas_w = int(round(block_w + pad * 2)) // S * S + S
    canvas_h = int(round(block_h + pad * 2)) // S * S + S

    layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    # Resolve every word's paint before drawing so stroke/fill order is global.
    placements = []
    for li, row in enumerate(marks):
        baseline = pad + li * line_step + half_leading + ascent
        centre_y = pad + (li + 0.5) * line_step
        align = style.get("textAlign", "center")
        if align == "left":
            x = pad
        elif align == "right":
            x = pad + (block_w - measured[li]["total"])
        else:
            x = pad + (block_w - measured[li]["total"]) / 2.0
        for wi, m in enumerate(row):
            width = measured[li]["widths"][wi]

            if m["emphasised"] and highlight_mode == "box":
                colour, boxed = box_text_rgb, True
            elif m["emphasised"] and highlight_mode != "none":
                colour, boxed = hi_rgb, False
            else:
                colour, boxed = fill_rgb, False

            placements.append({
                "x": x, "baseline": baseline, "centre_y": centre_y, "text": m["text"],
                "width": width, "colour": colour, "boxed": boxed,
                "base_font": m["base_font"],
                "scale": active_scale if m["active"] else 1.0,
            })
            x += width + space_w

    # CSS `transform: scale()` grows the word about its own centre without moving
    # its neighbours, so the popped word is re-measured but the layout is not.
    for p in placements:
        k = p["scale"]
        base = p["base_font"]
        if k == 1.0:
            p.update(font=base, spacing=spacing, stroke=stroke_w,
                     ascent=ascent, descent=descent, draw_x=p["x"], draw_baseline=p["baseline"])
            continue
        big = base.font_variant(size=max(1, int(round(base.size * k))))
        big_asc, big_desc = ascent * k, descent * k
        big_spacing = spacing * k
        big_w = _run_width(scratch, p["text"], big, big_spacing)
        p.update(font=big, spacing=big_spacing, stroke=int(round(stroke_w * k)),
                 ascent=big_asc, descent=big_desc,
                 draw_x=p["x"] + (p["width"] - big_w) / 2.0,
                 draw_baseline=p["centre_y"] + k * (p["baseline"] - p["centre_y"]),
                 width=big_w)

    # Pass 1 — highlight boxes sit furthest back.
    box_radius = max(0, int(round(float(style.get("bgRadius", 8) or 0) * scale * S)))
    for p in placements:
        if not p["boxed"]:
            continue
        px = line_step * 0.12 * p["scale"]
        rect = [p["draw_x"] - px, p["draw_baseline"] - p["ascent"] - px * 0.55,
                p["draw_x"] + p["width"] + px, p["draw_baseline"] + p["descent"] + px * 0.35]
        draw.rounded_rectangle(rect, radius=int(round(box_radius * p["scale"])), fill=box_rgb + (255,))

    # Pass 1.5 — glow halo if shadowType == 'glow'
    if style.get("shadowType") == "glow":
        glow_col = hex_to_rgb(style.get("shadowColor") or style.get("highlightColor") or "#ffd700")
        glow_blur_px = int(round(float(style.get("shadowBlur", 18) or 18) * scale * S * 0.45))
        if glow_blur_px > 1:
            glow_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
            glow_draw = ImageDraw.Draw(glow_layer)
            for p in placements:
                _draw_run(glow_draw, p["draw_x"], p["draw_baseline"], p["text"], p["font"], p["spacing"],
                          fill=glow_col + (255,), stroke_width=max(4, p["stroke"] + 6), stroke_fill=glow_col + (255,))
            glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(glow_blur_px))
            layer = Image.alpha_composite(glow_layer, layer)
            draw = ImageDraw.Draw(layer)

    # Pass 2 — stroke silhouettes, then pass 3 fills, matching `paint-order: stroke fill`.
    if stroke_w > 0:
        for p in placements:
            if p["boxed"] or p["stroke"] <= 0:
                continue
            _draw_run(draw, p["draw_x"], p["draw_baseline"], p["text"], p["font"], p["spacing"],
                      fill=stroke_rgb + (255,), stroke_width=p["stroke"], stroke_fill=stroke_rgb + (255,))
    for p in placements:
        _draw_run(draw, p["draw_x"], p["draw_baseline"], p["text"], p["font"], p["spacing"],
                  fill=p["colour"] + (255,))

    if style.get("italic"):
        # Inverse affine: sample x shifts left with height, tilting the top right.
        layer = layer.transform(
            (canvas_w, canvas_h), Image.AFFINE,
            (1, ITALIC_SHEAR, -ITALIC_SHEAR * canvas_h, 0, 1, 0),
            resample=Image.BICUBIC,
        )

    if style.get("flipH"):
        layer = layer.transpose(Image.FLIP_LEFT_RIGHT)

    # BOX over an integer supersample is an exact pixel average — unlike LANCZOS it
    # cannot overshoot, which would distort colours once alpha is divided back out.
    layer = layer.resize((canvas_w // S, canvas_h // S), Image.BOX)

    arr = np.asarray(layer).astype(np.float32)
    alpha = arr[:, :, 3] / 255.0
    # PIL composites glyphs onto transparent black, leaving colour premultiplied
    # by coverage; undo that to recover the true source colour CSS blends with.
    safe = np.maximum(alpha, 1e-6)[:, :, None]
    rgb = np.clip(arr[:, :, :3] / safe, 0, 255).astype(np.uint8)
    return rgb, alpha.astype(np.float32), layer.width, layer.height


def composite_difference(frame, rgb, alpha, x0, y0, opacity=1.0):
    """
    Applies one caption tile to a BGR frame exactly as CSS would:
        out = frame * (1 - a) + |frame - src| * a

    `frame` is modified in place; the tile is clipped to the frame bounds.
    """
    import numpy as np

    th, tw = alpha.shape
    fh, fw = frame.shape[:2]
    x0, y0 = int(x0), int(y0)

    sx, sy = max(0, -x0), max(0, -y0)
    dx, dy = max(0, x0), max(0, y0)
    w = min(tw - sx, fw - dx)
    h = min(th - sy, fh - dy)
    if w <= 0 or h <= 0 or opacity <= 0.001:
        return frame

    a = (alpha[sy:sy + h, sx:sx + w, None] * opacity).astype(np.float32)
    # cv2 frames are BGR; flip the tile's RGB to match.
    src = rgb[sy:sy + h, sx:sx + w, ::-1].astype(np.float32)
    region = frame[dy:dy + h, dx:dx + w].astype(np.float32)
    frame[dy:dy + h, dx:dx + w] = np.rint(
        region * (1.0 - a) + np.abs(region - src) * a
    ).astype(np.uint8)
    return frame


def render_difference_blend_video(
    video_path: str,
    captions: list,
    style_config: dict,
    output_dir: str,
    resolution: str = "original",
) -> str:
    """
    Renders `mix-blend-mode: difference` captions by compositing each frame as
    the browser would: out = frame*(1-a) + |frame - src|*a.
    """
    import cv2
    import numpy as np
    from PIL import ImageFont

    cap = cv2.VideoCapture(video_path)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0

    scale = (height / 520.0) if height >= width else (width / 640.0)
    font_px = max(12, int(round(float(style_config.get("fontSize", 32)) * scale)))
    face = style_face(style_config)
    font = ImageFont.truetype(face["path"], font_px * SUPERSAMPLE)
    # A real italic face needs no shear; the tile builder shears only synthetic italics.
    style_config = {**style_config, "italic": face["synth_italic"]}

    pos_x = int(round(width * float(style_config.get("xPercent", 50)) / 100.0))
    pos_y = int(round(height * float(style_config.get("yPercent", 82)) / 100.0))

    plan = transition_plan(style_config.get("transition", "Fade In + Slide Up"))
    trans_frames = max(1, int(round(fps * plan["seconds"])))
    slide_px = SLIDE_UP_PIXELS * (height / 1920.0) if height >= width else SLIDE_UP_PIXELS

    # Build the segment timeline up front; rasterise each tile on first use.
    timeline = []
    for c_idx, c in enumerate(captions):
        words = caption_words(c, style_config)
        if not words:
            continue
        keywords = keys_of(c)
        cap_start = int(round(float(c.get("start", 0.0)) * fps))
        for seg in highlight_segments(c, words, style_config, fps):
            timeline.append({**seg, "caption_start": cap_start, "words": words,
                             "y": int(round(height * float(lanes.lifted(style_config, c.get("line")).get("yPercent", 82)) / 100.0)),
                             "keywords": keywords, "key": (c_idx, seg["active"])})

    tile_cache = {}

    def get_tile(seg):
        key = seg["key"]
        if key not in tile_cache:
            if len(tile_cache) > 6:
                tile_cache.clear()
            tile_cache[key] = _build_caption_layer(
                seg["words"], seg["active"], seg["keywords"], style_config, font, scale,
                max_width=width * max_width(style_config) * SUPERSAMPLE,
            )
        return tile_cache[key]

    job_id = str(uuid.uuid4())[:8]
    res_label = resolution.lower().replace("p", "").strip()
    output_mp4_path = os.path.join(output_dir, f"reelix_export_{job_id}_{res_label}.mp4")
    temp_raw_mp4 = os.path.join(output_dir, f"temp_raw_{job_id}.mp4")

    scale_filter = []
    target_dim = {"720": 720, "480": 480, "360": 360, "240": 240}.get(res_label)
    if target_dim:
        scale_filter = ["-vf", f"scale='if(gt(ih,iw),{target_dim},-2)':'if(gt(ih,iw),-2,{target_dim})':flags=lanczos"]

    proc = subprocess.Popen(
        [*host.ffmpeg(), "-y", "-f", "rawvideo", "-vcodec", "rawvideo",
         "-s", f"{width}x{height}", "-pix_fmt", "bgr24", "-r", str(fps), "-i", "-",
         *scale_filter, *host.h264("fast", 18),
         "-pix_fmt", "yuv420p", temp_raw_mp4],
        stdin=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )

    frame_idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break

        lines_done = set()
        for seg in timeline:
            if not seg["start_frame"] <= frame_idx < seg["end_frame"] or seg["y"] in lines_done:
                continue
            lines_done.add(seg["y"])
            rgb, alpha, tw, th = get_tile(seg)

            entry = frame_idx - seg["caption_start"]
            progress = 1.0 if not plan["animates"] else min(1.0, max(0.0, entry / float(trans_frames)))
            opacity = progress if plan["fade"] else 1.0
            offset_y = int(round((1.0 - progress) * slide_px)) if plan["slide"] else 0

            # Kinetic pops scale the whole tile about its centre, like CSS transform: scale().
            if plan["pops"] and progress < 1.0:
                k = plan["scale_from"] + (1.0 - plan["scale_from"]) * progress
                sw, sh = max(1, int(round(tw * k))), max(1, int(round(th * k)))
                rgb = cv2.resize(rgb, (sw, sh), interpolation=cv2.INTER_AREA)
                alpha = cv2.resize(alpha, (sw, sh), interpolation=cv2.INTER_AREA)
                tw, th = sw, sh

            composite_difference(frame, rgb, alpha,
                                 pos_x - tw // 2, seg["y"] - th // 2 + offset_y, opacity)

        if frame_idx % 10 == 0 and stop.stopped():
            with stop.tidy(proc, temp_raw_mp4):
                stop.check()
        proc.stdin.write(frame.tobytes())
        frame_idx += 1

    cap.release()
    proc.stdin.close()
    proc.wait()

    subprocess.run(
        [get_ffmpeg_bin(), "-y", "-i", temp_raw_mp4, "-i", video_path,
         "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
         "-map", "0:v:0", "-map", "1:a:0?", output_mp4_path],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if os.path.exists(temp_raw_mp4):
        try:
            os.remove(temp_raw_mp4)
        except OSError:
            pass

    return output_mp4_path


# ──────────────────────────── LibASS burn-in path ────────────────────────────

def _sec_to_ass_time(s: float) -> str:
    h = int(s // 3600)
    m = int((s % 3600) // 60)
    sec = int(s % 60)
    cs = min(99, int(round((s - int(s)) * 100)))
    return f"{h}:{m:02d}:{sec:02d}.{cs:02d}"


def tamil_safe_style(style: dict, captions: list) -> dict:
    """
    Tamil script needs a font that has it, real shaping (LibASS, not the pixel compositors) and no
    letter-spacing. Mirrors tamilSafeStyle() in frontend/src/lib/captionStyle.js.
    """
    if not any(re.search(r"[\u0B80-\u0BFF]", c.get("translated_text") or "") for c in captions):
        return style
    family = style.get("fontFamily")
    return {**style, "fontFamily": family if family in TAMIL_FONTS else TAMIL_FONTS[0], "accentFontFamily": None,
            "letterSpacing": 0, "italic": False, "renderer": "dom", "duoPull": 0.2, "heroGap": max(0.1, float(style.get("heroGap") or 0)),
            "mixBlendMode": "normal", "lineHeight": max(1.34 if style.get("kinetic") else 1.2, float(style.get("lineHeight") or 1.05))}


def render_captioned_video(
    video_path: str,
    captions: list,
    style_config: dict,
    output_dir: str,
    resolution: str = "original",
    matte_dir: str = None,
    progress=None,
    placed=(),
) -> str:
    """
    Full export. `placed` are pictures and clips (services/inserts.py): they lie under every caption, some of them behind the person.
    Captions flagged `behind` are drawn first in the roto style, the person is laid back
    on top through the matte, then the ordinary captions are burned in over everything.
    """
    from services import inserts, roto

    report = progress or (lambda stage, fraction: None)
    hero = [c for c in captions if c.get("behind")]
    normal = [c for c in captions if not c.get("behind")]
    scraps = []
    try:
        source, matte, start = video_path, None, 0.05
        back = [e for e in placed if inserts.is_behind(e)]

        def scrap(kind):
            scraps.append(os.path.join(output_dir, f"{kind}_{uuid.uuid4().hex[:8]}.mp4"))
            return scraps[-1]
        if hero or back:
            spans = [*hero, *({"start": e["start"], "end": e["end"], "behind": True} for e in back)]
            matte = roto.matte_for(video_path, spans, matte_dir or output_dir,
                                   lambda f: report("Cutting out the person", 0.45 * f))["path"]
            start = 0.45
        if hero:
            under = video_path
            if back:
                under = inserts.draw(video_path, back, scrap("placed"), lambda f: report("Placing pictures behind the person", 0.45 + 0.1 * f))
            report("Placing text behind the person", 0.58)
            scraps.append(_render_captions(under, hero, tamil_safe_style(roto.hero_style(style_config), hero), output_dir, crf=12))
            source = roto.put_person_in_front(scraps[-1], video_path, matte, scrap("roto"))
            placed, matte, start = [e for e in placed if not inserts.is_behind(e)], None, 0.7
        # Without text behind the person, pictures, person and captions all go into the video in one go.
        return _render_captions(source, normal, tamil_safe_style(style_config, normal), output_dir, resolution, placed=placed, matte=matte,
                                progress=lambda f: report("Burning in captions" if not placed else "Placing your pictures and captions", start + (1 - start) * f))
    finally:
        for path in scraps:
            if os.path.exists(path):
                os.remove(path)


def _render_captions(
    video_path: str,
    captions: list,
    style_config: dict,
    output_dir: str,
    resolution: str = "original",
    crf: int = 18,
    progress=None,
    placed=(),
    matte=None,
) -> str:
    """
    Burns one set of captions in one style. The Negative Text renderer and difference
    blending route to the pixel compositors; everything else goes through LibASS.
    Captions on another text line stand a step higher (services/lanes.py).
    """
    if placed and (style_config.get("renderer") == "negative" or style_config.get("mixBlendMode") == "difference"):
        from services import inserts
        under = os.path.join(output_dir, f"placed_{uuid.uuid4().hex[:8]}.mp4")
        try:
            inserts.draw(video_path, placed, under, matte=matte, progress=progress and (lambda f: progress(f / 2)))
            return _render_captions(under, captions, style_config, output_dir, resolution, crf)
        finally:
            if os.path.exists(under):
                os.remove(under)
    own = [c for c in captions if isinstance(c.get("style"), dict)]
    if own and (style_config.get("renderer") == "negative" or style_config.get("mixBlendMode") == "difference"):
        under = _render_captions(video_path, [c for c in captions if c not in own], style_config, output_dir, crf=14, progress=progress and (lambda f: progress(f / 2)))
        try:
            return _render_captions(under, own, {**style_config, "renderer": "dom", "mixBlendMode": "normal"}, output_dir, resolution, crf, progress and (lambda f: progress(0.5 + f / 2)))
        finally:
            os.remove(under)
    if style_config.get("renderer") == "negative":
        from services.negative_text import render_negative_text_video
        return render_negative_text_video(
            video_path=video_path, captions=captions, style_config=style_config,
            output_dir=output_dir, resolution=resolution,
        )

    if style_config.get("mixBlendMode") == "difference":
        try:
            return render_difference_blend_video(
                video_path=video_path, captions=captions, style_config=style_config,
                output_dir=output_dir, resolution=resolution,
            )
        except Exception as e:
            print(f"Difference renderer fallback to ASS due to error: {e}")

    v_info = get_video_info(video_path)
    vid_w = int(v_info.get("width", 1080))
    vid_h = int(v_info.get("height", 1920))
    script = None
    for n, (look, own) in enumerate(lanes.by_line(captions, style_config) or [(style_config, captions)]):
        look = look if look is style_config else tamil_safe_style(look, own)
        draw = kinetic.ass_script if kinetic.is_kinetic(look) else partial(_ass_script, fps=float(v_info.get("fps", 30) or 30))
        script = _joined(script, draw(own, look, vid_w, vid_h), n)
    return _burn(video_path, script, v_info, output_dir, resolution, crf, progress, placed, matte)


def _joined(script, part, n):
    """Two subtitle files as one. The styles of the second get names of their own, for they can look different."""
    if script is None:
        return part
    part = re.sub(r"^Style: (\w+)", rf"Style: \g<1>x{n}", part, flags=re.M)
    part = re.sub(r"^(Dialogue: [^,]*,[^,]*,[^,]*,)(\w+)", rf"\g<1>\g<2>x{n}", part, flags=re.M)
    part = re.sub(r"\\r(HiBox|Default|ShadowSoft|GlowOuter|GlowInner|K)\b", rf"\\r\g<1>x{n}", part)
    head, events = script.split("[Events]", 1)
    styles = "\n".join(x for x in part.splitlines() if x.startswith("Style:"))
    lines = "\n".join(x for x in part.splitlines() if x.startswith("Dialogue:"))
    return f"{head.rstrip()}\n{styles}\n\n[Events]{events.rstrip()}\n{lines}"


def _ass_script(captions, style_config, vid_w, vid_h, fps=30.0) -> str:
    """The whole subtitle file for captions of one text line in an ordinary style."""
    scale = (vid_h / 520.0) if vid_h >= vid_w else (vid_w / 640.0)

    face = style_face(style_config)
    font_path = face["path"]
    ass_font_name = face["ass_family"]
    # Bold / Italic come from the face itself: asking LibASS for Bold on a face
    # that is not flagged bold makes it embolden the outlines (+9–15% ink on
    # Anton / Bebas Neue), which the browser never does.
    ass_bold = -1 if face["bold"] else 0
    ass_italic = -1 if face["italic"] else 0
    em_px = float(style_config.get("fontSize", 32)) * scale
    ass_font_size = max(12, int(round(em_px * face["size_ratio"])))

    text_color = hex_to_ass_color(style_config.get("color", "#FFFFFF"))
    highlight_color = hex_to_ass_color(style_config.get("highlightColor", "#facc15"))
    stroke_color = hex_to_ass_color(style_config.get("strokeColor", "#000000"))
    box_color = hex_to_ass_color(style_config.get("highlightBg", "#facc15"))
    box_text_color = hex_to_ass_color(style_config.get("highlightTextColor", "#0b0b0b"))

    position = style_config.get("position", "bottom")
    x_pct = float(style_config.get("xPercent", 50))
    y_pct = float(style_config.get("yPercent", 15 if position == "top" else 50 if position == "center" else 82))
    pos_x = int(round(vid_w * x_pct / 100.0))
    pos_y = int(round(vid_h * y_pct / 100.0))

    # \an5 centres LibASS's win-metric line box; the browser centres the CSS one.
    # Both average their baselines at (ascent - descent)/2, so align on that.
    _finfo = _ttf_info(font_path)
    _pil = ImageFont.truetype(font_path, max(1, int(round(em_px))))
    _asc, _desc = _pil.getmetrics()
    _win_span = (_finfo["win_asc"] - _finfo["win_desc"]) * em_px / _finfo["upem"]
    pos_y += int(round((_asc - _desc) / 2.0 - _win_span / 2.0))

    shadow_type = style_config.get("shadowType", "cinematic")
    is_glow = shadow_type == "glow"
    # A "cinematic" shadow is a *blurred* drop shadow in the preview. LibASS's
    # \shad is always crisp, so it is drawn as two blurred text layers under the
    # crisp text instead — the same two-pass drop-shadow buildShadowFilter() uses.
    is_soft = shadow_type == "cinematic" and float(style_config.get("shadowBlur", 14) or 0) > 0 \
        and float(style_config.get("shadowOpacity", 0.9) or 0) > 0

    ass_stroke = max(0, int(round(float(style_config.get("strokeWidth", 3.5)) * scale * 0.9)))
    if is_glow or is_soft or shadow_type == "none":
        ass_shadow = 0
    else:
        ass_shadow = max(0, int(round(float(style_config.get("shadowDistance", 4)) * scale * 0.8)))
    spacing = round(float(style_config.get("letterSpacing", 0) or 0) * scale, 1)
    italic_tag = f"\\fax{ITALIC_SHEAR}" if face["synth_italic"] else ""

    use_card = style_config.get("borderStyle") == 3 and \
        style_config.get("backgroundColor") not in (None, "", "transparent")
    back_colour = hex_to_ass_color(style_config.get("shadowColor", "#000000"), alpha="20")

    # Margins leave exactly the preview's 85% caption box for wrapping.
    margin_lr = int(round(vid_w * (1.0 - max_width(style_config)) / 2.0))

    style_fmt = ("Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
                 "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
                 "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding")

    ass_styles = [
        f"Style: Default,{ass_font_name},{ass_font_size},{text_color},&H000000FF,{stroke_color},"
        f"{back_colour},{ass_bold},{ass_italic},0,0,100,100,{spacing},0,1,{ass_stroke},{ass_shadow},5,{margin_lr},{margin_lr},40,1",
        # The word on top of a highlight box: no outline, the box itself is a vector shape (highlight_box).
        f"Style: HiBox,{ass_font_name},{ass_font_size},{box_text_color},&H000000FF,{box_color},"
        f"&H00000000,{ass_bold},{ass_italic},0,0,100,100,{spacing},0,1,0,0,5,{margin_lr},{margin_lr},40,1",
    ]

    soft_passes = []
    if is_soft:
        sh_color = hex_to_ass_color(style_config.get("shadowColor") or "#000000", alpha="00")
        sh_blur = float(style_config.get("shadowBlur", 14) or 14) * scale * 0.5   # CSS blur radius → sigma
        sh_dist = float(style_config.get("shadowDistance", 4) or 0) * scale
        sh_opacity = float(style_config.get("shadowOpacity", 0.9) or 0.9)
        for dy, blur, opacity in ((sh_dist, sh_blur, sh_opacity), (sh_dist * 1.5, sh_blur * 1.6, sh_opacity * 0.6)):
            alpha_hex = f"{max(0, min(255, int(round((1.0 - min(1.0, opacity)) * 255)))):02X}"
            soft_passes.append({"dy": int(round(dy)), "blur": round(max(0.5, blur), 1), "alpha": alpha_hex})
        # Shadow glyphs carry the same outline as the text so the silhouette matches.
        ass_styles.append(
            f"Style: ShadowSoft,{ass_font_name},{ass_font_size},{sh_color},&H000000FF,{sh_color},"
            f"&H00000000,{ass_bold},{ass_italic},0,0,100,100,{spacing},0,1,{ass_stroke},0,5,{margin_lr},{margin_lr},40,1"
        )

    if is_glow:
        glow_color_hex = style_config.get("shadowColor") or style_config.get("highlightColor") or "#ffd700"
        glow_ass_color = hex_to_ass_color(glow_color_hex, alpha="00")
        shadow_blur = float(style_config.get("shadowBlur", 20) or 20)
        shadow_opacity = float(style_config.get("shadowOpacity", 0.8) or 0.8)
        scaled_blur = shadow_blur * scale
        bord_outer = max(4, int(round(scaled_blur * 0.45)))
        bord_inner = max(2, int(round(scaled_blur * 0.23)))
        blur_outer = max(6, int(round(scaled_blur * 0.90)))
        blur_inner = max(3, int(round(scaled_blur * 0.48)))
        inner_alpha_hex = f"{max(0, min(240, int(round((1.0 - min(0.95, shadow_opacity)) * 255)))):02X}"
        outer_alpha_hex = f"{max(0, min(240, int(round((1.0 - min(0.85, shadow_opacity * 0.65)) * 255)))):02X}"

        ass_styles.extend([
            f"Style: GlowOuter,{ass_font_name},{ass_font_size},{glow_ass_color},&H000000FF,{glow_ass_color},"
            f"&H00000000,{ass_bold},{ass_italic},0,0,100,100,{spacing},0,1,{bord_outer},0,5,{margin_lr},{margin_lr},40,1",
            f"Style: GlowInner,{ass_font_name},{ass_font_size},{glow_ass_color},&H000000FF,{glow_ass_color},"
            f"&H00000000,{ass_bold},{ass_italic},0,0,100,100,{spacing},0,1,{bord_inner},0,5,{margin_lr},{margin_lr},40,1",
        ])

    ass_lines = [
        "[Script Info]", "ScriptType: v4.00+",
        f"PlayResX: {vid_w}", f"PlayResY: {vid_h}",
        "ScaledBorderAndShadow: yes", "WrapStyle: 1", "",
        "[V4+ Styles]", style_fmt,
        *ass_styles,
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    highlight_mode = style_config.get("highlightMode", "color")
    flip_tag = ("\\fry180" if style_config.get("flipH") else "") + italic_tag
    plan = transition_plan(style_config.get("transition", "Fade In + Slide Up"))
    slide_start_y = pos_y + max(10, int(round(SLIDE_UP_PIXELS * (vid_h / 1920.0))))

    active_pct = int(round(float(style_config.get("activeScale", 1.14) or 1.0) * 100))

    # Font pairing: the emphasised word switches family mid-line. Each family needs
    # its own \\fs because the CSS-pixel to ASS-Fontsize ratio is per-font.
    accent_family = style_config.get("accentFontFamily")
    accent_face = None
    if accent_family and accent_family != style_config.get("fontFamily"):
        accent_face = resolve_face(accent_family, style_config.get("fontWeight"),
                                   bool(style_config.get("accentItalic") or style_config.get("italic")))
    fit_limit = vid_w * max_width(style_config)

    def caption_font_tags(shrink):
        """
        Per-caption font tags: (\\fs override for a shrunk caption, accent-on, accent-off).
        A caption wider than the 85% box is scaled down as one unit, so the
        pairing font shrinks by the same factor.
        """
        size = max(12, int(round(ass_font_size * shrink)))
        # The fitted caption scales as a whole: font size AND letter spacing.
        fs_tag = f"\\fs{size}\\fsp{round(spacing * shrink, 1)}" if size != ass_font_size else ""
        if accent_face is None:
            return fs_tag, "", f"\\fs{size}" if fs_tag else ""
        accent_size = max(12, int(round(em_px * shrink * float(style_config.get("accentScale") or 1.0) * accent_face["size_ratio"])))
        # Each face carries its own bold flag; \\b switches LibASS between them without emboldening.
        on = f"\\fn{accent_face['ass_family']}\\fs{accent_size}\\b{1 if accent_face['bold'] else 0}\\i{1 if accent_face['italic'] else 0}"
        off = f"\\fn{ass_font_name}\\fs{size}\\b{1 if face['bold'] else 0}\\i{1 if face['italic'] else 0}"
        return fs_tag, on, off

    def emphasis_tags(active, first_segment=False, fonts=("", "", ""), tint=None):
        """Override tags for an emphasised word, and the tags restoring the base run."""
        fs_tag, accent_on, accent_off = fonts
        on, off = [], []
        if accent_on:
            on.append(accent_on)
            off.append(accent_off)
        elif fs_tag and highlight_mode == "box":
            # \r resets the font size; a shrunk caption must re-apply it.
            on.append(fs_tag)
            off.append(fs_tag)
        if active and active_pct != 100:
            on.append(scale_ramp_tags(plan, active_pct, first_segment))
            off.append(scale_ramp_tags(plan, 100, first_segment))

        if highlight_mode == "box":
            # \r swaps styles wholesale, so the pairing font is re-applied after it.
            return "{\\rHiBox" + "".join(on) + "}", "{\\rDefault" + "".join(off) + "}"
        if highlight_mode == "underline":
            on.append(f"\\c{tint or highlight_color}\\u1")
            off.append(f"\\c{text_color}\\u0")
        elif highlight_mode != "none" or tint:
            on.append(f"\\c{tint or highlight_color}")
            off.append(f"\\c{text_color}")

        if not on:
            return "", ""
        return "{" + "".join(on) + "}", "{" + "".join(off) + "}"

    fps_hint = fps or 30.0

    # Every caption line is its own event, so line spacing, alignment and the highlight boxes land
    # where the browser puts them (LibASS spaces lines by the font's win metrics, often far too loose).
    line_height = float(style_config.get("lineHeight", 1.05) or 1.05)
    align = style_config.get("textAlign", "center")
    accent_scale = float(style_config.get("accentScale") or 1.0)
    measure = ImageDraw.Draw(Image.new("L", (1, 1)))
    accent_pil = ImageFont.truetype(accent_face["path"], max(1, int(round(em_px * accent_scale)))) if accent_face else _pil

    def line_layout(line, marks, shrink):
        """[(left offset from the line's centre, width)] per word, and the line width, in video px."""
        widths = []
        for word, (active, emphasised) in zip(line, marks):
            w = measure.textlength(word["text"], font=accent_pil if emphasised else _pil) + spacing * len(word["text"])
            widths.append(w * shrink * (active_pct / 100 if active else 1))
        gap = (measure.textlength(" ", font=_pil) + spacing) * shrink
        total = sum(widths) + gap * (len(line) - 1)
        x, out = -total / 2, []
        for w in widths:
            out.append((x, w))
            x += w + gap
        return out, total

    HIDDEN = "\\alpha&HFF&"  # keeps its place in the line, so the other words stay where they are

    def own_word(when, word, cx, cy, own_face, size, own_spacing, colour, first, active=False, boxed=False, under=False):
        """
        A word with a look of its own, drawn apart from its line. (cx, cy) is the middle of its CSS box in the line; like the
        browser's transform it grows and turns around that middle and is then moved.
        """
        q = word["look"]
        flip = -1 if style_config.get("flipH") else 1
        f = own_face
        if q["font"] and (q["font"] in TAMIL_FONTS or not re.search(r"[\u0B80-\u0BFF]", word["text"])):
            f = resolve_face(q["font"], style_config.get("fontWeight"), False)
        size, own_spacing, turn = size * q["size"], own_spacing * q["size"], math.radians(q["rot"] * flip)
        x, y = cx + q["dx"] * vid_w * flip, cy + q["dy"] * vid_h
        pil = ImageFont.truetype(f["path"], 200)
        asc, desc = (m * size / 200 for m in pil.getmetrics())
        pct = active_pct if active else 100
        # from the middle of the CSS box to the middle of LibASS's win-metric box, turned along with the word
        nudge = ((asc - desc) / 2 - (f["win_asc"] - f["win_desc"]) * size / f["upem"] / 2) * pct / 100
        px, py = x - math.sin(turn) * nudge, y + math.cos(turn) * nudge
        middle, ms = vid_h * y_pct / 100.0, int(round(plan["seconds"] * 1000))
        look = (f"\\fn{f['ass_family']}\\fs{max(8.0, size * f['size_ratio']):.1f}\\b{1 if f['bold'] else 0}\\i{1 if f['italic'] else 0}\\fsp{own_spacing:.1f}"
                f"\\frz{-math.degrees(turn):.2f}" + ("\\fry180" if flip < 0 else "") + (f"\\fax{ITALIC_SHEAR}" if f["synth_italic"] else ""))

        def put(layer, style_name, dy=0, extra=""):
            if first and plan["animates"]:
                k, rise = plan["scale_from"], slide_start_y - pos_y if plan["slide"] else 0
                move = f"\\move({pos_x + (px - pos_x) * k:.1f},{middle + (py - middle) * k + rise + dy:.1f},{px:.1f},{py + dy:.1f},0,{ms})" + (f"\\fad({ms},0)" if plan["fade"] else "")
            else:
                move = f"\\pos({px:.1f},{py + dy:.1f})"
            scaled = scale_ramp_tags(plan, pct, first) if pct != 100 or (first and plan["pops"]) else ""
            ass_lines.append(f"Dialogue: {layer},{when},{style_name},,0,0,0,,{{\\an5\\q2{move}{look}{scaled}{extra}}}{word['text']}")

        edge = f"\\bord{ass_stroke * q['size']:.1f}"
        if is_soft:
            for k, sp in enumerate(soft_passes):
                put(20 + k, "ShadowSoft", sp["dy"], f"{edge}\\blur{sp['blur']}\\alpha&H{sp['alpha']}&")
        elif is_glow:
            put(20, "GlowOuter", 0, f"\\blur{blur_outer}\\alpha&H{outer_alpha_hex}&")
            put(21, "GlowInner", 0, f"\\blur{blur_inner}\\alpha&H{inner_alpha_hex}&")
        if boxed:
            wide = (measure.textlength(word["text"], font=pil) * size / 200 + own_spacing * len(word["text"]) + 0.26 * size) * pct / 100
            ass_lines.append(f"Dialogue: 22,{when},HiBox,,0,0,0,," + rounded_box(
                pos_x, y, x - pos_x, wide, (line_height + 0.04) * size * pct / 100, float(style_config.get("bgRadius", 8) or 0) * scale * q["size"],
                box_color, first, f"\\frz{-math.degrees(turn):.2f}"))
            put(23, "HiBox")
        else:
            put(23, "Default", 0, f"{edge}\\c{colour}" + ("\\u1" if under else ""))

    def rounded_box(cx, cy, dx, w, h, r, color, first, turned=""):
        """Vector rounded rectangle centred at (cx + dx, cy), playing the caption's entry animation."""
        r = max(0.0, min(r, h / 2, w / 2))
        k = r * 0.4477
        path = (f"m {r:.1f} 0 l {w - r:.1f} 0 b {w - k:.1f} 0 {w:.1f} {k:.1f} {w:.1f} {r:.1f} "
                f"l {w:.1f} {h - r:.1f} b {w:.1f} {h - k:.1f} {w - k:.1f} {h:.1f} {w - r:.1f} {h:.1f} "
                f"l {r:.1f} {h:.1f} b {k:.1f} {h:.1f} 0 {h - k:.1f} 0 {h - r:.1f} "
                f"l 0 {r:.1f} b 0 {k:.1f} {k:.1f} 0 {r:.1f} 0")
        tag = f"\\an5\\bord0\\shad0\\1c{color}{turned}"
        ms = int(round(plan["seconds"] * 1000))
        if first and plan["animates"]:
            rise = slide_start_y - pos_y if plan["slide"] else 0
            tag += f"\\move({cx + dx * plan['scale_from']:.1f},{cy + rise:.1f},{cx + dx:.1f},{cy:.1f},0,{ms})"
            if plan["fade"]:
                tag += f"\\fad({ms},0)"
            if plan["pops"]:
                pct = int(round(plan["scale_from"] * 100))
                tag += f"\\fscx{pct}\\fscy{pct}\\t(0,{ms},\\fscx100\\fscy100)"
        else:
            tag += f"\\pos({cx + dx:.1f},{cy:.1f})"
        return f"{{{tag}\\p1}}{path}{{\\p0}}"

    def highlight_box(line_x, base_y, left, width, shrink, grow, first):
        """The box behind one emphasised word, matching buildWordStyle() in the preview."""
        em = em_px * shrink * grow
        dx = (left + width / 2 - spacing * shrink / 2) * (-1 if style_config.get("flipH") else 1)
        return rounded_box(line_x, base_y - (_asc - _desc) / 2 * shrink * grow, dx, width + 0.26 * em, (line_height + 0.04) * em,
                           float(style_config.get("bgRadius", 8) or 0) * scale * grow, box_color, first)

    def duo_events(rows, seg, first, shrink):
        """
        A two-line caption: every row in its own font, the lower one pulled up under the rest and drawn over it.
        Row boxes are lineHeight × their own size high, exactly like the flex rows in VideoPreview.jsx.
        """
        when = f"{_sec_to_ass_time(seg['start_frame'] / fps_hint)},{_sec_to_ass_time(seg['end_frame'] / fps_hint)}"
        em, flip = em_px * shrink, -1 if style_config.get("flipH") else 1
        shapes = []
        for line, start, lower in rows:
            f = lower_face(style_config) if lower else face
            size, gap = em * (accent_scale if lower else 1.0), 0.26
            pil = ImageFont.truetype(f["path"], 200)
            own_spacing = 0.0 if lower else spacing * shrink
            widths = [measure.textlength(w["text"], font=pil) * size / 200 + own_spacing * len(w["text"]) for w in line]
            asc, desc = (m * size / 200 for m in pil.getmetrics())
            shapes.append({
                "widths": widths, "step": gap * size, "line": line, "start": start, "lower": lower, "face": f, "size": size, "high": line_height * size,
                "wide": sum(widths) + gap * size * (len(line) - 1), "spacing": own_spacing,
                "gap": gap * size - measure.textlength(" ", font=pil) * size / 200,
                # from the middle of the CSS row to the middle of LibASS's win-metric box, both on the same baseline
                "nudge": (asc - desc) / 2 - (f["win_asc"] - f["win_desc"]) * size / f["upem"] / 2,
            })
        pull = float(style_config.get("duoPull") or 0) * em if len(shapes) > 1 else 0.0
        block_w, block_h = max(s["wide"] for s in shapes), sum(s["high"] for s in shapes) - pull
        middle = vid_h * y_pct / 100.0
        if use_card:
            pad = float(style_config.get("bgPadding", 6) or 0) * scale
            ass_lines.append(f"Dialogue: 0,{when},HiBox,,0,0,0,," + rounded_box(
                pos_x, middle, 0, block_w + 3.2 * pad, block_h + 2 * pad, float(style_config.get("bgRadius", 12) or 0) * scale,
                hex_to_ass_color(style_config.get("backgroundColor", "#000000")), first))
        top = middle - block_h / 2
        for i, s in enumerate(shapes):
            if s["lower"]:
                top -= pull
            side = {"left": -1, "right": 1}.get(align, 0) * flip
            x = int(round(pos_x + side * (block_w - s["wide"]) / 2))
            row_y = top + s["high"] / 2
            y = row_y + s["nudge"]
            top += s["high"]
            f, colour = s["face"], highlight_color if s["lower"] else text_color
            look = (f"\\fn{f['ass_family']}\\fs{max(12, int(round(s['size'] * f['size_ratio'])))}\\b{1 if f['bold'] else 0}"
                    f"\\i{1 if f['italic'] else 0}\\fsp{s['spacing']:.1f}")
            turn = ("\\fry180" if flip < 0 else "") + (f"\\fax{ITALIC_SHEAR}" if f["synth_italic"] else "")
            spoken = [style_config.get("karaoke", True) and s["start"] + j == seg["active"] for j in range(len(s["line"]))]
            left = -s["wide"] / 2
            for word, w, on in zip(s["line"], s["widths"], spoken):
                if word.get("look"):
                    own_word(when, word, x + flip * (left + w / 2), row_y, f, s["size"], s["spacing"], highlight_color if on else colour, first, on)
                left += w + s["step"]
            if all(w.get("look") for w in s["line"]):
                continue
            spoken = [on and not w.get("look") for on, w in zip(spoken, s["line"])]
            if any(spoken) and active_pct != 100:  # a popped word makes the line taller: hold the baseline
                y -= (f["win_asc"] - f["win_desc"]) * s["size"] / f["upem"] / 2 * (active_pct / 100 - 1)

            def text(coloured, seen="00"):
                out = []
                for word, on in zip(s["line"], spoken):
                    if word.get("look"):
                        out.append(f"{{{HIDDEN}}}{word['text']}{{\\alpha&H{seen}&}}")
                        continue
                    grow = [scale_ramp_tags(plan, p, first) for p in (active_pct, 100)] if on and active_pct != 100 else ["", ""]
                    tint = [f"\\c{highlight_color}", f"\\c{colour}"] if on and coloured else ["", ""]
                    a, b = (g + t for g, t in zip(grow, tint))
                    out.append(f"{{{a}}}{word['text']}{{{b}}}" if a or b else word["text"])
                return f"{{\\fsp{s['gap']:.1f}}} {{\\fsp{s['spacing']:.1f}}}".join(out)

            def put(layer, style_name, dy=0, extra="", coloured=False, seen="00"):
                at_y = int(round(y + dy))
                tags = entry_motion_tags(plan, x, at_y, at_y + slide_start_y - pos_y, turn, first)
                ass_lines.append(f"Dialogue: {layer},{when},{style_name},,0,0,0,,{{{tags}{look}{extra}}}{text(coloured, seen)}")

            base = 1 + 3 * i  # the lower line, shadow and all, lies over the one above
            if is_soft:
                for k, sp in enumerate(soft_passes):
                    put(base + k, "ShadowSoft", sp["dy"], f"\\blur{sp['blur']}\\alpha&H{sp['alpha']}&", seen=sp["alpha"])
            elif is_glow:
                put(base, "GlowOuter", 0, f"\\blur{blur_outer}\\alpha&H{outer_alpha_hex}&", seen=outer_alpha_hex)
                put(base + 1, "GlowInner", 0, f"\\blur{blur_inner}\\alpha&H{inner_alpha_hex}&", seen=inner_alpha_hex)
            put(base + 2, "Default", 0, f"\\c{colour}", True)

    for c in captions:
        words = caption_words(c, style_config)
        if not words:
            continue
        keywords = keys_of(c)
        # words the editor chose are seen as well where the template's highlight is no colour of its own
        hot = plain_emphasis(style_config)
        own_tint = hex_to_ass_color(hot) if keywords == OWN and highlight_mode != "box" and (highlight_mode == "none" or hot != (style_config.get("highlightColor") or "#facc15")) else None
        per_line = max(1, int(style_config.get("maxWordsPerLine", 3) or 3))
        segments = highlight_segments(c, words, style_config, fps_hint)
        shrink = fit_shrink(words, style_config, _pil, em_px, fit_limit, keywords)
        if is_duo(style_config):
            for seg_idx, seg in enumerate(segments):
                duo_events(caption_rows(words, style_config, keywords), seg, seg_idx == 0, shrink)
            continue
        fonts = caption_font_tags(shrink)
        fs_tag, accent_on, accent_off = fonts

        for seg_idx, seg in enumerate(segments):
            t_start = _sec_to_ass_time(seg["start_frame"] / fps_hint)
            t_end = _sec_to_ass_time(seg["end_frame"] / fps_hint)

            rendered_lines = []
            glow_lines = []
            marks = []
            for li, line in enumerate(wrap_into_lines(words, per_line)):
                parts = []
                glow_parts = []
                marks.append([])
                for wi, word in enumerate(line):
                    text = word["text"]
                    active = style_config.get("karaoke", True) and li * per_line + wi == seg["active"]
                    if word.get("look"):  # stays in the line unseen and at rest; drawn below by own_word()
                        strong = active or is_special(word, keywords)
                        marks[-1].append((False, strong))
                        on, off = (accent_on, accent_off) if strong else ("", "")
                        parts.append(f"{{{on}{HIDDEN}}}{text}{{{off}\\alpha&H00&}}")
                        glow_parts.append(f"{{{on}{HIDDEN}}}{text}{{{off}\\alpha&H@@&}}")
                        continue
                    marks[-1].append((active, active or is_special(word, keywords)))
                    if marks[-1][-1][1]:
                        open_tag, close_tag = emphasis_tags(active, seg_idx == 0, fonts, own_tint if is_special(word, keywords) else None)
                        parts.append(f"{open_tag}{text}{close_tag}")
                    else:
                        parts.append(text)

                    if is_glow or is_soft:
                        g_open, g_close = [], []
                        if accent_on:
                            g_open.append(accent_on)
                            g_close.append(accent_off)
                        if active and active_pct != 100:
                            g_open.append(scale_ramp_tags(plan, active_pct, seg_idx == 0))
                            g_close.append(scale_ramp_tags(plan, 100, seg_idx == 0))
                        if g_open:
                            glow_parts.append(f"{{{ ''.join(g_open) }}}{text}{{{ ''.join(g_close) }}}")
                        else:
                            glow_parts.append(text)

                rendered_lines.append(" ".join(parts))
                if is_glow or is_soft:
                    glow_lines.append(" ".join(glow_parts))

            first = seg_idx == 0  # the entry animation belongs to the caption, not each karaoke step
            layouts = [line_layout(line, m, shrink) for line, m in zip(wrap_into_lines(words, per_line), marks)]
            block_w = max(total for _, total in layouts)
            if use_card:
                pad = float(style_config.get("bgPadding", 6) or 0) * scale
                centre = pos_y + _win_span / 2 - (_asc - _desc) / 2  # undo the LibASS baseline shift in pos_y
                ass_lines.append(f"Dialogue: 2,{t_start},{t_end},HiBox,,0,0,0,," + rounded_box(
                    pos_x, centre, 0, block_w + 3.2 * pad, len(layouts) * line_height * em_px * shrink + 2 * pad,
                    float(style_config.get("bgRadius", 12) or 0) * scale,
                    hex_to_ass_color(style_config.get("backgroundColor", "#000000")), first))
            for li, (body, (offsets, total)) in enumerate(zip(rendered_lines, layouts)):
                side = {"left": -1, "right": 1}.get(align, 0) * (-1 if style_config.get("flipH") else 1)
                line_x = int(round(pos_x + side * (block_w - total) / 2))
                step = (li - (len(layouts) - 1) / 2.0) * line_height * em_px * shrink
                grow = active_pct / 100 if any(a for a, _ in marks[li]) else 1.0
                # A popped word makes LibASS's line taller, which would push its neighbours down: hold the baseline.
                line_y = int(round(pos_y + step - _win_span / 2 * shrink * (grow - 1)))
                base_y = pos_y + step + _win_span / 2 * shrink

                def at(dy=0):
                    return entry_motion_tags(plan, line_x, line_y + dy, slide_start_y - pos_y + line_y + dy, flip_tag, first) + fs_tag

                line_words = words[li * per_line:(li + 1) * per_line]
                for wi, (word, (left, width), (_, strong)) in enumerate(zip(line_words, offsets, marks[li])):
                    if word.get("look"):
                        paired = strong and accent_face is not None
                        own_word(f"{t_start},{t_end}", word, line_x + (-1 if style_config.get("flipH") else 1) * (left + width / 2), vid_h * y_pct / 100.0 + step,
                                 accent_face if paired else face, em_px * shrink * (accent_scale if paired else 1.0), spacing * shrink,
                                 own_tint if own_tint and is_special(word, keywords) else highlight_color if strong and highlight_mode not in ("none", "box") else text_color, first,
                                 style_config.get("karaoke", True) and li * per_line + wi == seg["active"], strong and highlight_mode == "box", strong and highlight_mode == "underline")
                if all(w.get("look") for w in line_words):
                    continue

                def event(layer, style_name, tags, text):
                    ass_lines.append(f"Dialogue: {layer},{t_start},{t_end},{style_name},,0,0,0,,{tags}{text}")

                if is_soft:
                    # Blurred copies underneath, offset straight down like drop-shadow(0 dist blur).
                    for layer, sp in enumerate(soft_passes):
                        event(layer, "ShadowSoft", f"{{{at(sp['dy'])}\\blur{sp['blur']}\\alpha&H{sp['alpha']}&}}", glow_lines[li].replace("@@", sp["alpha"]))
                elif is_glow:
                    event(0, "GlowOuter", f"{{{at()}\\blur{blur_outer}\\alpha&H{outer_alpha_hex}&}}", glow_lines[li].replace("@@", outer_alpha_hex))
                    event(1, "GlowInner", f"{{{at()}\\blur{blur_inner}\\alpha&H{inner_alpha_hex}&}}", glow_lines[li].replace("@@", inner_alpha_hex))
                if highlight_mode == "box":
                    for word, (left, width), (active, emphasised) in zip(line_words, offsets, marks[li]):
                        if emphasised and not word.get("look"):
                            event(2, "HiBox", "", highlight_box(line_x, base_y, left, width, shrink, active_pct / 100 if active else 1.0, first))
                event(3, "Default", f"{{{at()}}}", body)

    return "\n".join(ass_lines)


def _burn(video_path, script, v_info, output_dir, resolution, crf, progress, placed=(), matte=None) -> str:
    """Encodes the video with a finished subtitle file drawn into it, over the pictures in `placed`."""
    job_id = str(uuid.uuid4())[:8]
    res_label = resolution.lower().replace("p", "").strip()
    ass_path = os.path.join(output_dir, f"sub_{job_id}.ass")
    with open(ass_path, "w", encoding="utf-8") as f:
        f.write(script)

    ass_filter_path = ass_path.replace("\\", "/").replace(":", "\\:")
    fonts_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "fonts")).replace("\\", "/").replace(":", "\\:")
    output_mp4_path = os.path.join(output_dir, f"reelix_export_{job_id}_{res_label}.mp4")

    scale_filter = ""
    target_dim = {"720": 720, "480": 480, "360": 360, "240": 240}.get(res_label)
    if target_dim:
        scale_filter = f",scale='if(gt(ih,iw),{target_dim},-2)':'if(gt(ih,iw),-2,{target_dim})':flags=lanczos"

    def build_cmd(vf):
        if placed:
            inputs, graph, last = scene
            with open(os.path.join(folder, "graph.txt"), "w", encoding="utf-8") as f:
                f.write(f"{graph};[{last}]{vf},format=yuv420p[out]")
            return [*host.ffmpeg(), "-y", "-v", "error", "-progress", "pipe:1", "-nostats", *host.reading(), "-i", video_path, *inputs,
                    "-/filter_complex", os.path.join(folder, "graph.txt"), "-map", "[out]", "-map", "0:a?", *host.h264("fast", crf),
                    "-t", f"{v_info['duration']:.4f}", "-c:a", "copy", "-movflags", "+faststart", output_mp4_path]
        return [*host.ffmpeg(), "-y", "-v", "error", "-progress", "pipe:1", "-nostats", *host.reading(), "-i", video_path, "-vf", vf,
                *host.h264("fast", crf), "-pix_fmt", "yuv420p",
                "-c:a", "copy", "-movflags", "+faststart", output_mp4_path]

    def encode(vf):
        with open(ass_path + ".log", "w+", encoding="utf-8", errors="ignore") as log:
            proc = subprocess.Popen(build_cmd(vf), stdout=subprocess.PIPE, stderr=log, text=True)
            with stop.tidy(proc, output_mp4_path):
                for line in proc.stdout:
                    if progress and line.startswith("out_time_us=") and line[12:].strip().isdigit():
                        progress(min(1.0, int(line[12:]) / 1e6 / max(0.1, v_info.get("duration") or 0.1)))
                code = proc.wait()
            log.seek(0)
            detail = log.read()[-800:]
        os.remove(ass_path + ".log")
        return code, detail

    # shaping=complex: Tamil (and every Indic script) needs HarfBuzz to join vowel signs.
    with tempfile.TemporaryDirectory() as tmp:
        folder = tmp
        if placed:
            from services import inserts
            scene = inserts.scene(list(placed), v_info["width"], v_info["height"], v_info["fps"], tmp, matte)
        code, detail = encode(f"ass='{ass_filter_path}':fontsdir='{fonts_dir}':shaping=complex{scale_filter}")
    if code != 0:
        raise RuntimeError(f"FFmpeg rendering error: {detail}")

    os.remove(ass_path)
    return output_mp4_path
