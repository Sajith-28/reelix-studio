"""
REELIX — renders a client edit frame by frame: zooms, grade, people cut out, titles, clips, logo, follow button, end card.

Every measure below was read from the client's finished videos (positions as a share of the frame, sizes in pixels of a
1080-wide frame, times in seconds). One drawing routine serves the small preview and the final export, so what the
editor sees is what comes out.
"""

import base64
import copy
import hashlib
import json
import math
import os
import pickle
import re
import subprocess
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, features

from services import camera, clients, lanes, roto, stop, studio, title_looks
from services.audio import get_ffmpeg_bin, get_video_info

WHITE, LIME, RED, YELLOW, BLACK = (255, 255, 255), (182, 255, 72), (255, 34, 24), (252, 240, 0), (0, 0, 0)
# The client's colours as light falls on them, from the top of the letters to their foot; the colour itself is in the middle.
SNOW, LEAF = ((255, 255, 255), (255, 255, 255), (222, 227, 235)), ((226, 255, 142), LIME, (126, 222, 26))
FLAME, SUN = ((255, 92, 62), RED, (190, 8, 12)), ((255, 252, 150), YELLOW, (246, 186, 0))
PALE, GOLD = ((255, 255, 246), (255, 246, 142), (245, 200, 44)), ((255, 252, 226), (254, 222, 134), (222, 152, 44))


def ease(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def glide(x):
    """Fast at first, then settling very softly."""
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 4


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


# ───────────────────────────── text ─────────────────────────────

IN, OUT = 0.52, 0.34  # seconds a single letter takes to arrive and to leave


class Line:
    """
    One line of lettering; `ink` is premultiplied RGB, `alpha` its coverage, both float32.
    With `only` = (first, last) just those letters are drawn, at the very place they have in the whole line.
    """

    def __init__(self, font_path, text, size, fill, scale, *, shadow="soft", shear=0.0, tracking=0.0, only=None, glow=None):
        self.text, self.shadow, self.glow, s = text, shadow, glow, size * scale
        self.size = s
        font = ImageFont.truetype(font_path, max(6, int(round(s))))
        # Impact stands in for the client's Helvetica Inserat, which sets its letters closer and its words further apart.
        stand_in = os.path.basename(font_path).lower() == "impact.ttf"
        gap = (tracking - (0.018 if stand_in else 0)) * s
        pad = int(s * 0.5) + 6
        advance = [font.getlength(text[: i + 1]) - font.getlength(text[:i]) for i in range(len(text))]
        x, starts = float(pad), []
        for a, ch in zip(advance, text):
            starts.append(x)
            x += a + gap + (0.08 * s if stand_in and ch == " " else 0)
        asc, desc = font.getmetrics()
        w, h = int(x + pad + shear * (asc + desc)), asc + desc + pad * 2
        base = pad + asc
        self.w, self.h, self.base, self.shear = w, h, base, shear
        self.letters, m = [], np.zeros((h, w), np.float32)
        room = int(0.4 * s + shear * (asc + desc)) + 2
        head, foot = h, 0  # of the whole line, also when only a word of it is drawn: the colours run over all of it alike
        for i, (ch, cx) in enumerate(zip(text, starts)):
            if ch.isspace():
                continue
            if isinstance(fill[0], tuple):
                box = font.getbbox(ch)
                head, foot = min(head, pad + box[1]), max(foot, pad + box[3])
            if only and not only[0] <= i < only[1]:
                continue
            left = int(cx) - room
            one = Image.new("L", (int(advance[i]) + 2 * room, h), 0)
            ImageDraw.Draw(one).text((cx - left, pad), ch, font=font, fill=255)
            g = np.asarray(one)
            if shear:
                g = cv2.warpAffine(g, np.float32([[1, -shear, shear * base], [0, 1, 0]]), (g.shape[1], h), flags=cv2.INTER_LINEAR)
            ys, xs = np.flatnonzero(g.max(axis=1)), np.flatnonzero(g.max(axis=0))
            if len(ys):
                g = g[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1].astype(np.float32) / 255
                self.letters.append((i, left + int(xs[0]), int(ys[0]), g))
                self._drop(m, g, left + int(xs[0]), int(ys[0]))
        rows, cols = np.flatnonzero(m.max(axis=1) > 0.5), np.flatnonzero(m.max(axis=0) > 0.5)
        self.top, self.bottom = (int(rows[0]), int(rows[-1])) if len(rows) else (pad, base)
        self.left, self.right = (int(cols[0]), int(cols[-1])) if len(cols) else (0, w)
        if isinstance(fill[0], tuple):  # vertical gradient across the letters
            t, steps = np.clip((np.arange(h) - head) / max(1, foot - head), 0, 1), np.linspace(0, 1, len(fill))
            self.col = np.stack([np.interp(t, steps, [c[i] for c in fill]) for i in range(3)], axis=1).astype(np.float32)[:, None, :]
        else:
            self.col = np.full((1, 1, 3), fill, np.float32)
        # Only the part around the letters is worked on: a single word of a long line needs a fraction of the line's sheet.
        room = int(s * 0.5) + 6
        xs = [(x, x + g.shape[1]) for _, x, _, g in self.letters] or [(0, 1)]
        ys = [(y, y + g.shape[0]) for _, _, y, g in self.letters] or [(0, 1)]
        self.view = (max(0, min(a for a, _ in xs) - room), max(0, min(a for a, _ in ys) - room), min(w, max(b for _, b in xs) + room), min(h, max(b for _, b in ys) + room))
        x0, y0, x1, y1 = self.view
        part = self._dress(m[y0:y1, x0:x1])
        self.ink, self.alpha = np.zeros((h, w, 3), np.float32), np.zeros((h, w), np.float32)
        self.ink[y0:y1, x0:x1], self.alpha[y0:y1, x0:x1] = part
        self.part = (*part, x0, y0)

    @staticmethod
    def _drop(sheet, g, x, y):
        H, W = sheet.shape
        x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + g.shape[1]), min(H, y + g.shape[0])
        if x1 > x0 and y1 > y0:
            np.maximum(sheet[y0:y1, x0:x1], g[y0 - y:y1 - y, x0 - x:x1 - x], out=sheet[y0:y1, x0:x1])

    @staticmethod
    def _moved(m, dx, dy):
        """The map moved by a part of a pixel or more, to the right and down."""
        if float(dx).is_integer() and float(dy).is_integer() and abs(dx) < m.shape[1] and abs(dy) < m.shape[0]:
            return np.roll(np.roll(m, int(dy), 0), int(dx), 1)
        return cv2.warpAffine(m, np.float32([[1, 0, dx], [0, 1, dy]]), (m.shape[1], m.shape[0]), flags=cv2.INTER_LINEAR)

    @staticmethod
    def _haze(m, sigma):
        """A wide blur, done on a smaller copy: nobody can tell, and it takes a tenth of the time."""
        f = int(sigma / 2.5)
        if f < 2:
            return cv2.GaussianBlur(m, (0, 0), max(0.5, sigma))
        small = cv2.resize(m, (max(2, m.shape[1] // f), max(2, m.shape[0] // f)), interpolation=cv2.INTER_AREA)
        return cv2.resize(cv2.GaussianBlur(small, (0, 0), sigma / f), (m.shape[1], m.shape[0]), interpolation=cv2.INTER_LINEAR)

    def _dress(self, m):
        """Colour, edges and shadow for a coverage map, so letters on the move carry a true shadow of their own."""
        s, shadow = self.size, self.shadow
        col = self.col if self.col.shape[0] == 1 else self.col[self.view[1]:self.view[3]]
        if shadow == "none":
            return col * m[..., None], m
        solid = None
        if shadow == "block":  # solid extrusion: outline plus a stack of offsets to the lower right
            n = max(2, int(round(s * 0.055)))
            edge = max(1, int(round(s * 0.022)))
            solid = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (edge * 2 + 1, edge * 2 + 1)))
            dark = (14, 11, 10)
        elif shadow == "hard":
            n, solid, dark = max(2, int(round(s * 0.04))), m, (74, 6, 8)
        if solid is not None:
            body, reach = solid, 1
            while reach < n + 1:  # twice as far with every step
                step = min(reach, n + 1 - reach)
                further = body.copy()
                np.maximum(further[step:, step:], body[:-step, :-step], out=further[step:, step:])
                body, reach = further, reach + step
        else:
            body, dark = m, BLACK
        # A crisp dark edge, a soft shadow close by and a wide shade: readable on a white shirt and calm on a dark one.
        near = self._haze(self._moved(body, s * 0.012, s * 0.026), s * 0.02)
        soft = self._haze(self._moved(body, s * 0.012, s * 0.05), s * 0.055)
        wide = self._haze(self._moved(body, 0, s * 0.065), s * 0.1)
        shade = 1 - (1 - near * 0.6) * (1 - soft * 0.42) * (1 - wide * 0.4)
        # Light from above: a bright upper edge and a darker lower one, inside the letters so that their shape stays the same.
        e = max(0.5, s * 0.012)
        up, down = cv2.subtract(m, self._moved(m, 0, e)), cv2.subtract(m, self._moved(m, 0, -e))
        np.maximum(up, 0, out=up)
        np.maximum(down, 0, out=down)
        lit, deep = m * up * np.float32(0.7), 1 - np.float32(0.34) * down
        ink = col * ((m - lit) * deep)[..., None]
        ink += (np.float32(255) * lit * deep)[..., None]
        alpha = m
        if solid is not None:
            under = body * (1 - m)
            ink += np.array(dark, np.float32) * under[..., None]
            alpha = m + under
        if self.glow:  # coloured light around the letters, on top of their shade
            light = (1 - (1 - self._haze(m, s * 0.045) * 0.7) * (1 - self._haze(m, s * 0.11) * 0.5)) * (1 - alpha)
            ink += np.array(self.glow, np.float32) * light[..., None]
            alpha = alpha + light
        return ink.astype(np.float32, copy=False), (alpha + shade * (1 - alpha)).astype(np.float32, copy=False)

    def moment(self, t, left, pace=1.0):
        """
        (ink, alpha, x, y) t seconds after the first letter sets off and `left` seconds before the line is gone. Letters follow
        each other: each one rises into place out of a slight blur, and lifts away again the same way at the end.
        """
        t, left, last = t / pace, left / pace, max(1, len(self.text) - 1)
        enter, leave = min(0.034, 0.32 / last), min(0.014, 0.14 / last)
        if t >= IN + enter * last and left >= OUT + leave * last:
            return self.part
        x0, y0, x1, y1 = self.view
        m = np.zeros((y1 - y0, x1 - x0), np.float32)
        for i, x, y, g in self.letters:
            u, v = min(1.0, (t - enter * i) / IN), min(1.0, (left - leave * (last - i)) / OUT)
            if u <= 0 or v <= 0:
                continue
            away, gone = 1 - glide(u) - 0.18 * u * math.sin(math.pi * u), (1 - v) ** 2  # a little past its place, then softly back
            top, soft = y + self.size * (0.42 * away - 0.3 * gone), self.size * (0.055 * max(0.0, away) + 0.045 * gone)
            if soft > 0.35:
                r = int(soft * 2.6) + 1
                g = cv2.GaussianBlur(cv2.copyMakeBorder(g, r, r, r, r, cv2.BORDER_CONSTANT), (0, 0), soft)
                x, top = x - r, top - r
            whole = math.floor(top)
            if top - whole > 0.02:  # between two pixels: without this slow motion would tremble
                g = cv2.warpAffine(g, np.float32([[1, 0, 0], [0, 1, top - whole]]), (g.shape[1], g.shape[0] + 1), flags=cv2.INTER_LINEAR)
            self._drop(m, g * np.float32(smooth(u / 0.5) * smooth(v / 0.85)), x - x0, whole - y0)
        return (*self._dress(m), x0, y0)


class Layer:
    """A transparent sheet that takes the same paint as a frame, with room around the frame so nothing is cut at its edge."""

    def __init__(self, W, H):
        self.shape, self.pad = (H, W, 3), int(0.4 * W)
        size = (H + 2 * self.pad, W + 2 * self.pad)
        self.ink, self.alpha, self.box = np.zeros((*size, 3), np.float32), np.zeros(size, np.float32), None

    def clear(self):
        if self.box:
            x0, y0, x1, y1 = self.box
            self.ink[y0:y1, x0:x1] = 0
            self.alpha[y0:y1, x0:x1] = 0
        self.box = None

    def add(self, ink, alpha, x, y, opacity, extra):
        h, w = alpha.shape
        H, W = self.alpha.shape
        x, y = int(round(x)) + self.pad, int(round(y)) + self.pad
        x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
        if x1 <= x0 or y1 <= y0:
            return
        sl, at = (slice(y0 - y, y1 - y), slice(x0 - x, x1 - x)), (slice(y0, y1), slice(x0, x1))
        k = np.float32(opacity) if extra is None else extra[sl] * np.float32(opacity)
        a, c = alpha[sl] * k, ink[sl] * (k if extra is None else k[..., None])
        self.ink[at] = self.ink[at] * (1 - a[..., None]) + c
        self.alpha[at] = self.alpha[at] * (1 - a) + a
        b = self.box
        self.box = (x0, y0, x1, y1) if b is None else (min(b[0], x0), min(b[1], y0), max(b[2], x1), max(b[3], y1))

    def cut(self):
        """(ink, alpha, x, y) of what was painted, x / y counted from the frame's corner; None when empty."""
        if not self.box:
            return None
        x0, y0, x1, y1 = self.box
        return self.ink[y0:y1, x0:x1], self.alpha[y0:y1, x0:x1], x0 - self.pad, y0 - self.pad


def paint(frame, ink, alpha, x, y, opacity=1.0, extra=None):
    """Lays premultiplied ink onto a BGR uint8 frame (or a Layer)."""
    if opacity <= 0.004:
        return
    if isinstance(frame, Layer):
        frame.add(ink, alpha, x, y, opacity, extra)
        return
    h, w = alpha.shape
    H, W = frame.shape[:2]
    x, y = int(round(x)), int(round(y))
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    sl = (slice(y0 - y, y1 - y), slice(x0 - x, x1 - x))
    a, c = alpha[sl], ink[sl]
    if extra is not None:
        k = extra[sl] * opacity
        a, c = a * k, c * k[..., None]
    elif opacity < 1:
        a, c = a * opacity, c * opacity
    roi = frame[y0:y1, x0:x1]
    roi[:] = np.clip(roi * (1 - a[..., None]) + c[..., ::-1], 0, 255).astype(np.uint8)


def rgba(image):
    """PIL RGBA → premultiplied float ink and alpha."""
    arr = np.asarray(image.convert("RGBA")).astype(np.float32)
    a = arr[..., 3] / 255
    return arr[..., :3] * a[..., None], a


def is_back(e):
    """Drawn between the background and the speaker."""
    if e["type"] == "media":
        return bool(e.get("file")) and (e["layout"] == "behind" or (e["layout"] == "card" and bool(e.get("behind"))))
    return bool(e.get("behind")) and e["type"] in studio.FRONT


@lru_cache(maxsize=512)
def _long(path, text):
    """Width of a text at size 200."""
    return ImageFont.truetype(path, 200).getlength(text)


@lru_cache(maxsize=256)
def _cap(path):
    """Height of a capital letter at size 200."""
    box = ImageFont.truetype(path, 200).getbbox("H")
    return max(20, box[3] - box[1])


def slot_of(e, key):
    """What a client's saved font belongs to: the same line in every title of this kind."""
    return f"{e['type']}.{'line' if key.startswith('line') else key}"


@lru_cache(maxsize=64)
def _lettering(font, text, size, fill, k, shadow, shear, tracking, only, glow=None):
    return Line(font, text, size, fill, k, shadow=shadow, shear=shear, tracking=tracking, only=only, glow=glow)


def parts_of(e):
    """Names of the pieces of an element that can be placed on their own: lines, or words of a line that was split."""
    kind = e["type"]
    if kind == "follow":
        return [""]
    rows = [(f"line{i}", ln["text"]) for i, ln in enumerate(e.get("lines") or [])] if kind == "specs" else \
        [("text", e.get("text") or "")] if kind == "model" else [("text", e.get("text") or "Tata"), ("hands", "")] if kind == "bye" else \
        [("bottom", e.get("bottom") or "")] if kind == "accent" else [("top", e.get("top") or ""), ("bottom", e.get("bottom") or "")]
    out = []
    for key, text in rows:
        n = len(text.split())
        if key == "hands" or n:
            out += [f"{key}.{i}" for i in range(n)] if n > 1 and key in (e.get("split") or ()) else [key]
    return out


# ───────────────────────────── renderer ─────────────────────────────

MOVING = (".mp4", ".mov", ".webm", ".m4v")


def _untagged(path, info):
    """Filter prefix for clips that do not say which colours they use: like browsers, HD counts as BT.709 and small ones as BT.601."""
    try:
        said = subprocess.run([get_ffmpeg_bin().replace("ffmpeg", "ffprobe") if os.path.sep in get_ffmpeg_bin() else "ffprobe", "-v", "error", "-select_streams", "v:0",
                               "-show_entries", "stream=color_space", "-of", "csv=p=0", path], capture_output=True, text=True, timeout=20).stdout.strip().strip(",")
    except (OSError, subprocess.TimeoutExpired):
        said = "unknown"
    return "" if said not in ("", "unknown", "N/A") else f"setparams=colorspace={'bt709' if min(info['width'], info['height']) >= 720 else 'smpte170m'},"


class Clip:
    """Plays a stretch of a video file round and round, reading one frame at a time so long clips need no memory."""

    def __init__(self, path, w, h, fps, look, start, length):
        self.args, self.size, self.fps, self.start = (path, look), (w, h), fps, start
        self.count, self.run, self.n, self.frame = max(1, int(length * fps + 1e-6)), None, -1, None
        self.recent, self.lock = OrderedDict(), threading.Lock()  # frames are drawn side by side, so they are not asked for in strict order

    def at(self, n):
        n %= self.count
        with self.lock:
            if n not in self.recent:
                self.recent[n] = self._read(n)
                while len(self.recent) > 14:
                    self.recent.popitem(last=False)
            return self.recent[n]

    def _read(self, n):
        if self.run is None or n < self.n or n > self.n + 3 * self.fps:
            self.close()
            self.run = subprocess.Popen([get_ffmpeg_bin(), "-v", "error", "-ss", f"{self.start + n / self.fps:.4f}", "-i", self.args[0], "-vf",
                                         f"{self.args[1]},fps={self.fps:g}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self.n = n - 1
        w, h = self.size
        while self.n < n:
            raw = self.run.stdout.read(w * h * 3)
            if len(raw) == w * h * 3:
                self.frame = np.frombuffer(raw, np.uint8).reshape(h, w, 3)
            self.n += 1  # past the end of the file the last picture stays
        return self.frame

    def close(self):
        if self.run:
            self.run.stdout.close()
            self.run.kill()
            self.run.wait()
            self.run = None


class Studio:
    def __init__(self, pack, options, W, H, fps, seconds):
        self.pack, self.o, self.W, self.H, self.fps, self.seconds = pack, {**pack["options"], **(options or {})}, W, H, fps, seconds
        self.k = W / 1080.0
        self.font = {r: clients.font(pack, r) for r in ("Heavy", "Italic", "ThinSerif", "ThinRoman", "Wide")}
        y, x = np.mgrid[0:H, 0:W].astype(np.float32)
        y, x = y / H, np.abs(x / W * 2 - 1)
        # Dark floor and soft side edges, as measured: 100% until 70% down, 80% at 0.8, 48% at 0.9, 9% at the bottom.
        fall = np.interp(y, [0, 0.12, 0.3, 0.7, 0.8, 0.9, 1.0], [0.9, 0.94, 0.98, 0.99, 0.8, 0.48, 0.09])
        side = 1 - 0.18 * np.clip((x - 0.55) / 0.45, 0, 1) ** 1.6
        self.edges = cv2.merge([(fall * side).astype(np.float32)] * 3) if self.o.get("dark_edges") else None
        self.edges8 = np.round(self.edges * 255).astype(np.uint8) if self.edges is not None else None  # the same for whole frames, much quicker
        self.logo = self._image("logo.png", width=min(0.9, max(0.06, float(self.o.get("logo_w") or 0.215))))
        card = os.path.join(pack["path"], "endcard.jpg")
        for ext in (".png", ".jpg", ".jpeg"):
            if os.path.isfile(os.path.join(pack["path"], "endcard" + ext)):
                card = os.path.join(pack["path"], "endcard" + ext)
                break
        self.card = _file(card, os.path.getmtime(card), None) if self.o.get("endcard") and os.path.isfile(card) else None
        self.media, self.loading = {}, threading.Lock()
        self.boxes = {}  # element id → [left, top, right, bottom] as shares of the frame, for the handles in the editor
        self.current, self.shift, self.grow, self.pivot = None, (0.0, 0.0), 1.0, 0.74
        self.sheets, self.depth = [], 0  # one per level: a turned line inside a turned title needs two
        self.only = None  # draw just this part of a title
        self.now, self.life, self.pace = 0.0, 1.0, 1.0

    def anchor(self, e):
        """The point an element grows and turns around before it is moved, as shares of the frame. The editor uses it too."""
        if e["type"] == "media":
            return tuple(float(e[k]) if e.get(k) is not None else d for k, d in (("cx", 0.5), ("cy", 0.7395)))
        return 0.5, {"price": 0.23 if e.get("behind") else 0.71, "model": 0.186 if e.get("behind") else 0.695, "follow": 0.72,
                     "specs": 0.73 if self.o.get("spec_style") == "lime" else 0.775}.get(e["type"], 0.74)

    def turned(self, frame, degrees, cx, cy, draw):
        """Runs draw(target) and lays the result down turned clockwise around (cx, cy), in pixels."""
        if abs(degrees or 0) < 0.05:
            draw(frame)
            return
        if len(self.sheets) == self.depth:
            self.sheets.append(Layer(self.W, self.H))
        sheet = self.sheets[self.depth]
        sheet.clear()
        self.depth += 1
        draw(sheet)
        self.depth -= 1
        got = sheet.cut()
        if got is None:
            return
        ink, alpha, x, y = got
        h, w = alpha.shape
        c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
        corners = [(cx + (px - cx) * c - (py - cy) * s, cy + (px - cx) * s + (py - cy) * c) for px, py in ((x, y), (x + w, y), (x, y + h), (x + w, y + h))]
        x0, y0 = (math.floor(min(p[i] for p in corners)) - 1 for i in (0, 1))
        x1, y1 = (math.ceil(max(p[i] for p in corners)) + 1 for i in (0, 1))
        M = np.float32([[c, -s, cx + (x - cx) * c - (y - cy) * s - x0], [s, c, cy + (x - cx) * s + (y - cy) * c - y0]])
        size = (x1 - x0, y1 - y0)
        paint(frame, cv2.warpAffine(ink, M, size, flags=cv2.INTER_LINEAR), cv2.warpAffine(alpha, M, size, flags=cv2.INTER_LINEAR), x0, y0)

    def element(self, frame, e, t):
        """One title or follow button, turned by its own angle."""
        ax, ay = self.anchor(e)
        cx, cy = (ax + float(e.get("dx") or 0)) * self.W, (ay + float(e.get("dy") or 0)) * self.H
        self.turned(frame, float(e.get("rot") or 0), cx, cy, lambda f: self.follow(f, e, t) if e["type"] == "follow" else self.title(f, e, t))

    def mark(self, x0, y0, x1, y1, name=None):
        name = name or self.current
        if name:
            b = self.boxes.get(name, [9.0, 9.0, -9.0, -9.0])
            self.boxes[name] = [min(b[0], x0 / self.W), min(b[1], y0 / self.H), max(b[2], x1 / self.W), max(b[3], y1 / self.H)]

    def _image(self, name, width):
        path = os.path.join(self.pack["path"], name)
        if not os.path.isfile(path):
            return None
        return _file(path, os.path.getmtime(path), int(self.W * width))

    # ── text blocks ──
    def line(self, role, text, size, fill, shadow="soft", shear=0.0, tracking=0.0, only=None, glow=None):
        return _lettering(self.font[role], text, size, fill, self.k, shadow, shear, tracking, only, glow)

    @lru_cache(maxsize=256)
    def fit(self, role, text, size, max_width):
        """Largest size up to `size` at which the text is at most max_width (1080 px space)."""
        f = ImageFont.truetype(self.font[role], 200)
        return min(size, 200 * max_width / max(1.0, f.getlength(text)))

    def heavy_size(self, text):
        n = len(text)
        return self.fit("Heavy", text, 230 if n <= 2 else 165 if n <= 7 else 186 if any(c.isdigit() for c in text) else 96, 720)

    def place(self, line, base_y, cx=0.5):
        """Top-left corner that centres the lettering on cx with its baseline at base_y (pixels), plus the editor's own offset."""
        mid = self.pivot * self.H
        return ((0.5 + (cx - 0.5) * self.grow + self.shift[0]) * self.W - (line.left + line.right) / 2,
                mid + (base_y - mid) * self.grow + self.shift[1] * self.H - line.base)

    def make(self, role, text, size, fill, **kw):
        return self.line(role, text, round(size * self.grow, 1), fill, **kw)

    def worn(self, e, key, name, role, size, fill, kw):
        """
        (role, size, fill, kw, line it dresses like) of a word that was emphasised, or set back to normal, against the style of its
        line; None for a word that looks like its line. The special style is the one this very title has: the lime italic of a
        two-line title, the red of a price, the gold of "Best Laptop".
        """
        em, look = ((e.get("parts") or {}).get(name) or {}).get("em"), title_looks.chosen(e, self.o)
        if em is None or bool(em) == title_looks.special(e, key, look):
            return None
        kind, big = e["type"], (title_looks.LOOKS[look] or {}).get("big", 1.0)
        if em:
            new, col, more = {"price": ("Heavy", FLAME, {"shadow": "hard"}), "best": ("Wide", GOLD, {"shear": 0.2})}.get(kind, ("ThinSerif" if e.get("thin") else "Italic", LEAF, {}))
            like, scale = f"{kind}.bottom", 1.2 / (big if title_looks.KIND[new] != "lead" else 1.0)
        else:
            new, col, more = ("ThinRoman", SNOW, {}) if kind == "price" else ("ThinSerif", PALE, {}) if kind == "best" and look == title_looks.OWN else ("Heavy", SNOW, {})
            like, scale = f"{kind}.top" if kind in ("price", "best") else "pair.top", 0.85 * (big if title_looks.KIND[role] != "lead" else 1.0)
        return new, size * scale * _cap(self.font[role]) / _cap(self.font[new]), col, more, like

    def lettering(self, e, key, name, role, text, size, fill, only, grow=1.0, like=None, **kw):
        """The line in the font the editor picked for it, else the one saved for this client, else the client's own style."""
        parts, look = e.get("parts") or {}, title_looks.LOOKS[title_looks.chosen(e, self.o)]
        twin = like.split(".")[1] if like and like.startswith(e["type"] + ".") else None  # a word dressed like the other line takes the font that line was given
        others = (twin, f"{twin}.0") if like else (key,)
        pick = next((f for f in ((parts.get(n) or {}).get("font") for n in (name, *others)) if f), None) or (
            look[title_looks.KIND[role]] if look else (self.pack.get("title_fonts") or {}).get(like or slot_of(e, key)))
        path = clients.font_file(self.pack, pick)
        if look:
            fill = look["fills"].get({SNOW: "lead", LEAF: "accent", FLAME: "alert", SUN: "tech", PALE: "spec", GOLD: "spec"}.get(fill), fill)
            kw = {**kw, "shadow": look["shadow"] or ("soft" if kw.get("shadow") == "block" else kw.get("shadow", "soft")), "glow": look["glow"] if fill in (look["fills"]["accent"], look["fills"]["tech"]) else None}
            if title_looks.KIND[role] != "lead":
                size *= min(look["big"], 1.08) if key.startswith("line") else look["big"]  # narrow letters may be taller, unless lines stand close
            if title_looks.KIND[role] in look["caps"]:
                text = text.upper()
        if not path:
            return self.make(role, text, size * grow, fill, only=only, **kw)
        # Same height of capitals as the font it replaces, and never wider than the picture allows.
        size *= _cap(self.font[role]) / _cap(path)
        size = min(size, 200 * 940 / max(1.0, _long(path, text)))
        slant = look["slant"].get(title_looks.KIND[role], 0.0) if look and pick == look[title_looks.KIND[role]] else 0.0
        return _lettering(path, text, round(size * grow * self.grow, 1), fill, self.k, kw.get("shadow", "soft"), slant, -0.02 if slant else 0.0, only, kw.get("glow"))

    def put(self, frame, e, key, role, text, size, fill, base=0.0, cx=0.5, at=None, wait=0.0, climb=False, **kw):
        """
        One line of a title. The line, or each word once it was split, carries its own place, size and angle from
        e["parts"]: it grows and turns around its own middle, so the others stay where they are.
        """
        if not (text or "").strip():
            return
        whole = self.make(role, text, size, fill, **kw)
        x, y = at or self.place(whole, base, cx)
        words = [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]
        pieces = [(f"{key}.{i}", w) for i, w in enumerate(words)] if len(words) > 1 and key in (e.get("split") or ()) else [(key, None)]
        t, left = self.now - wait, self.life - self.now
        if len(pieces) > 1:  # the words stand where the line has them in the font chosen for the line, so splitting it moves nothing
            row = self.lettering(e, key, key, role, text, size, fill, None, **kw)
            x += (whole.left + whole.right - row.left - row.right) / 2
            y += (whole.top + whole.bottom - row.top - row.bottom) / 2
        mixed = self.mixed(e, key, role, text, size, fill, pieces, whole, x, y, kw)
        for name, span in pieces:
            if self.only is not None and name != self.only:
                continue
            q = (e.get("parts") or {}).get(name) or {}
            g = min(4.0, max(0.2, float(q.get("size") or 1)))
            if mixed:
                (role_, size_, fill_, kw_), shrink, hx, hy = mixed[name]
                ln = self.lettering(e, key, name, role_, text, size_, fill_, span, g * shrink, **kw_)
            else:
                own = whole if span is None else self.lettering(e, key, key, role, text, size, fill, span, **kw)
                ln = self.lettering(e, key, name, role, text, size, fill, span, g, **kw)
                hx, hy = x + (own.left + own.right) / 2, y + (own.top + own.bottom) / 2
            mx = hx + float(q.get("dx") or 0) * self.W * self.grow
            my = hy + float(q.get("dy") or 0) * self.H * self.grow
            px, py = mx - (ln.left + ln.right) / 2, my - (ln.top + ln.bottom) / 2
            for mark in (f"{e.get('id')}/{name}", e.get("id")):
                self.mark(px + ln.left, py + ln.top, px + ln.right, py + ln.bottom, mark)
            if t <= 0:
                continue
            if climb:
                self.turned(frame, float(q.get("rot") or 0), mx, my, lambda f, ln=ln, px=px, py=py: self.climb(f, ln, px, py, t, left))
            else:
                ink, alpha, ox, oy = ln.moment(t, left, self.pace)
                self.turned(frame, float(q.get("rot") or 0), mx, my, lambda f, a=ink, b=alpha, px=px + ox, py=py + oy: paint(f, a, b, px, py))

    def mixed(self, e, key, role, text, size, fill, pieces, whole, x, y, kw):
        """
        A line in which words wear another style than the line: {word: (its style, scale, middle x, middle y)}. The words are set
        side by side on one baseline again, for they became wider or narrower. None when every word looks like its line.
        """
        worn = {name: self.worn(e, key, name, role, size, fill, kw) for name, _ in pieces}
        if not any(worn.values()):
            return None
        style = {n: (w[0], w[1], w[2], {**w[3], "like": w[4]}) if w else (role, size, fill, kw) for n, w in worn.items()}
        plain = whole if len(pieces) == 1 else self.lettering(e, key, key, role, text, size, fill, None, **kw)
        base = [plain if span is None else self.lettering(e, key, key, role, text, size, fill, span, **kw) for _, span in pieces]
        gaps = [max(0.12 * plain.size, b.left - a.right) for a, b in zip(base, base[1:])] + [0.0]

        def row(scale):
            return [self.lettering(e, key, n, style[n][0], text, style[n][1], style[n][2], span, scale, **style[n][3]) for n, span in pieces]
        lines = row(1.0)
        wide = sum(ln.right - ln.left for ln in lines) + sum(gaps)
        shrink = round(min(1.0, 940 * self.k * self.grow / wide), 3)
        if shrink < 1:
            lines, gaps = row(shrink), [g * shrink for g in gaps]
            wide = sum(ln.right - ln.left for ln in lines) + sum(gaps)
        left, ground, out = x + (plain.left + plain.right - wide) / 2, y + plain.base, {}
        for (name, _), ln, gap in zip(pieces, lines, gaps):
            out[name] = (style[name], shrink, left + (ln.right - ln.left) / 2, ground - ln.base + (ln.top + ln.bottom) / 2)
            left += ln.right - ln.left + gap
        return out

    def climb(self, frame, line, x, y, t, left):
        """Climbs out from behind an invisible edge; leaves with a soft wipe to the right."""
        shift = (1 - glide(t / (0.5 * self.pace))) * (line.bottom - line.top) * 1.2
        edge = line.bottom + 8 * self.k
        keep = np.repeat(np.clip((edge - (np.arange(line.h)[:, None] + shift)) / (6 * self.k) + 1, 0, 1).astype(np.float32), line.w, axis=1)
        gone = 1 - left / (0.36 * self.pace)
        if gone > 0:
            soft = 0.22 * line.w
            keep = keep * np.clip((np.arange(line.w)[None, :] - (line.w + soft) * smooth(gone) + soft) / soft, 0, 1).astype(np.float32)
        paint(frame, line.ink, line.alpha, x, y + shift, smooth(t / (0.16 * self.pace)), keep)

    def title(self, frame, e, t):
        kind, self.life, H = e["type"], e["end"] - e["start"], self.H
        self.now, self.pace = t, min(1.0, self.life / 1.4)  # a short title moves faster so it can still be read
        self.current, self.shift = e.get("id"), (float(e.get("dx") or 0), float(e.get("dy") or 0))
        self.grow = min(4.0, max(0.2, float(e.get("size") or 1)))
        self.pivot = self.anchor(e)[1]
        gap = min(0.1, max(-0.02, float(e.get("gap") or 0))) * H  # more room between the lines, chosen in the editor
        if kind == "pair":
            # A white line, then the italic one that tucks under it.
            top, bottom, red, rise = e.get("top") or "", e.get("bottom") or "", e.get("red"), bool(e.get("rise"))
            role = "ThinSerif" if e.get("thin") else "Italic"
            size = self.fit(role, bottom, 184 if e.get("thin") else 162, 890)
            look = title_looks.LOOKS[title_looks.chosen(e, self.o)]
            lead = (0.55 + (look["apart"] if look else 0)) * size * self.k  # upright letters do not tuck under the line above
            low = 0.755 * H + lead * 0.5 + size * self.k * 0.2
            # White may touch the coloured line; an emphasised word has its colour and would melt into it, so then the line stands clear.
            stressed = bottom.strip() and any(q.get("em") for k, q in (e.get("parts") or {}).items() if k.split(".")[0] == "top")
            clear = max(0.0, 0.84 * size * self.k - lead) if stressed else 0.0
            self.put(frame, e, "top", "Heavy", top, self.heavy_size(top), FLAME if red else SNOW, low - lead - clear - gap, shadow="hard" if red else "soft", climb=rise)
            self.put(frame, e, "bottom", role, bottom, size, LEAF, low, wait=(0.07 if rise else 0.14) * self.pace, climb=rise)
        elif kind == "accent":
            self.put(frame, e, "bottom", "Italic", e["bottom"], self.fit("Italic", e["bottom"], 171, 890), LEAF, 0.735 * H)
        elif kind == "price":
            y = 0.182 if e.get("behind") else 0.66
            self.put(frame, e, "top", "ThinRoman", e["top"], 262, SNOW, y * H - gap)
            self.put(frame, e, "bottom", "Heavy", e["bottom"], self.fit("Heavy", e["bottom"], 226, 830), FLAME, (y + 0.105) * H, wait=0.12 * self.pace, shadow="hard")
        elif kind == "model":
            gold = self.o.get("spec_style") != "lime"
            role = "Wide" if gold else "Heavy"
            self.put(frame, e, "text", role, e["text"], self.fit(role, e["text"], 196 if gold else 225, 760), SUN,
                     (0.186 if e.get("behind") else 0.695) * H, shadow="block", shear=0.2 if gold else 0.17, tracking=-0.02 if gold else 0.03)
        elif kind == "specs":
            self.specs(frame, e, t)
        elif kind == "best":
            self.put(frame, e, "top", "ThinSerif", e["top"], 225, PALE, 0.735 * H - gap)
            self.put(frame, e, "bottom", "Wide", e["bottom"], self.fit("Wide", e["bottom"], 172, 800), GOLD, 0.808 * H, wait=0.12 * self.pace, shear=0.2)
        elif kind == "bye":
            self.put(frame, e, "text", "ThinSerif", e.get("text") or "Tata", 225, PALE, 0.69 * H, cx=0.29)
            if self.only in (None, "hands"):
                self.wave(frame, e, t)

    def wave(self, frame, e, t):
        """Two waving hands beside the goodbye."""
        q = (e.get("parts") or {}).get("hands") or {}
        g = min(4.0, max(0.2, float(q.get("size") or 1))) * self.grow
        mx = (0.5 + (0.715 - 0.5 + float(q.get("dx") or 0)) * self.grow + self.shift[0]) * self.W
        my = (self.pivot + (0.665 - self.pivot + float(q.get("dy") or 0)) * self.grow + self.shift[1]) * self.H

        def draw(f):
            for i, side in enumerate((-0.115, 0.115)):
                ink, al = self.hand(int(round(math.sin((t * 9 + i) * 1.6) * 3)) * 5, round(g, 2))
                x, y = mx + side * g * self.W - al.shape[1] / 2, my - al.shape[0] / 2
                for mark in (f"{e.get('id')}/hands", e.get("id")):
                    self.mark(x, y, x + al.shape[1], y + al.shape[0], mark)
                u = (t - 0.12 - i * 0.06) / 0.4
                if u > 0:
                    paint(f, ink, al, x, y + (1 - glide(u)) * 0.03 * self.H, smooth(u / 0.5) * smooth((self.life - t) / 0.28))
        self.turned(frame, float(q.get("rot") or 0), mx, my, draw)

    @lru_cache(maxsize=16)
    def hand(self, angle, grow=1.0):
        wave = "\U0001F44B" + ("\U0001F3FB" if features.check("raqm") else "")  # without it Pillow draws the skin tone as a square of its own
        try:
            f = ImageFont.truetype(os.path.join(os.environ.get("SystemRoot", "C:/Windows"), "Fonts", "seguiemj.ttf"), 218)
            im = Image.new("RGBA", (330, 330), (0, 0, 0, 0))
            ImageDraw.Draw(im).text((165, 165), wave, font=f, embedded_color=True, anchor="mm")
        except OSError:
            im = Image.new("RGBA", (330, 330), (0, 0, 0, 0))
            try:  # Linux: this font has its pictures in one size only
                f = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf", 109)
                small = Image.new("RGBA", (165, 165), (0, 0, 0, 0))
                ImageDraw.Draw(small).text((82, 82), wave, font=f, embedded_color=True, anchor="mm")
                im = small.resize((330, 330), Image.LANCZOS)
            except OSError:
                pass
        side = max(8, int(300 * self.k * grow))
        return rgba(im.rotate(angle, resample=Image.BICUBIC).resize((side, side), Image.LANCZOS))

    def specs(self, frame, e, t):
        """Lines arrive as they are spoken; the block re-centres itself each time one joins."""
        gold, rows = self.o.get("spec_style") != "lime", []
        for i, ln in enumerate(e["lines"]):
            txt = ln["text"]
            if gold:
                size = self.fit("Wide", txt, 122 if "Core" in txt else (134 if i == 0 else 172), 900)
                rows.append((f"line{i}", ("Wide", txt, size, PALE), {"shear": 0.2, "tracking": -0.02}, ln["at"] - e["start"]))
            else:
                rows.append((f"line{i}", ("Heavy", txt, self.fit("Heavy", txt, 168 if i == 0 else 195, 830), LEAF), {}, ln["at"] - e["start"]))
        rows = [r for r in rows if r[1][1].strip()]
        lines = [self.make(*what, **how) for _, what, how, _ in rows]
        gap = max(0.0, 0.012 + float(e.get("gap") or 0)) * self.H * self.grow
        shown = [glide((t - at) / 0.5) if t > at else 0.0 for *_, at in rows]
        total = sum((ln.bottom - ln.top) * s for ln, s in zip(lines, shown)) + gap * max(0.0, sum(shown) - 1)
        y = (self.pivot + self.shift[1]) * self.H - total / 2
        for (key, what, how, at), ln, s in zip(rows, lines, shown):
            if s > 0:
                self.put(frame, e, key, *what, at=((0.5 + self.shift[0]) * self.W - (ln.left + ln.right) / 2, y - ln.top), wait=at, **how)
                y += (ln.bottom - ln.top + gap) * s

    # ── pictures ──
    def framed(self, e, w, h, t, life):
        """The element's picture filling w×h with the editor's own framing: pz zooms in, px / py move the picture (-1…1)."""
        z = min(4.0, max(1.0, float(e.get("pz") or 1)))
        px, py = (min(1.0, max(-1.0, float(e.get(k) or 0))) for k in ("px", "py"))
        im = self.picture(e.get("file"), w, h, t, life, px, py, studio.chosen(e))
        if im is None or z == 1.0:
            return im
        M = np.float32([[z, 0, (1 - z) * w / 2 * (1 - px)], [0, z, (1 - z) * h / 2 * (1 - py)]])
        return cv2.warpAffine(im, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def picture(self, name, w, h, t, life, px=0.0, py=0.0, span=None):
        """Frame of a library photo or clip filling w×h; photos drift slowly so they never look frozen. `span` = chosen part of a clip."""
        path = clients.media_path(self.pack, name)
        if not path:
            return None
        key = (name, w, h, round(px, 2), round(py, 2), span)
        with self.loading:
            self._open(key, path, w, h, px, py, span)
        kind, data = self.media[key]
        if kind == "clip":
            return data.at(int(t * self.fps + 1e-6))
        if kind == "photo":
            # A photo behaves like a slow camera move: pushing in while drifting sideways.
            go = min(1.0, t / max(0.5, life))
            z = (1.0 + 0.14 * go) / 1.1
            free_x, free_y = data.shape[1] * z - w, data.shape[0] * z - h
            x = free_x * min(1.0, max(0.0, (1 - px) / 2 + 0.12 * (go - 0.5)))
            M = np.float32([[z, 0, -x], [0, z, -free_y * (1 - py) / 2]])
            return cv2.warpAffine(data, M, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return None

    def _open(self, key, path, w, h, px, py, span):
        if key in self.media:
            return
        if os.path.splitext(path)[1].lower() in MOVING:
            from services.cutter import tone_map
            info = get_video_info(path)
            look = (f"{_untagged(path, info)}scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}:(iw-ow)*{(1 - px) / 2:.3f}:(ih-oh)*{(1 - py) / 2:.3f}"
                    f"{tone_map(info.get('transfer', ''))}")
            first = min(max(0.0, span[0]), max(0.0, info["duration"] - 0.2)) if span else 0.0
            last = min(span[1], info["duration"]) if span else info["duration"]
            self.media[key] = ("clip", Clip(path, w, h, self.fps, look, first, max(0.2, last - first)))
        else:
            try:
                im = np.asarray(Image.open(path).convert("RGBA"))
                clear = im[..., 3].min() < 250
                im = im[..., [2, 1, 0, 3]] if clear else im[..., 2::-1]
                im = np.ascontiguousarray(im)
                z = max(w / im.shape[1], h / im.shape[0]) * 1.1
                self.media[key] = ("photo", cv2.resize(im, (max(w, int(im.shape[1] * z)), max(h, int(im.shape[0] * z))), interpolation=cv2.INTER_AREA if z < 1 else cv2.INTER_CUBIC))
            except OSError:
                self.media[key] = ("none", None)

    def banner(self, frame, e, t):
        """Photo across the top, behind the speaker, over a waving line that fills with red while it plays."""
        W, H, life = self.W, self.H, e["end"] - e["start"]
        h = int(min(0.6, max(0.16, float(e.get("h") or 0.315))) * H)
        self.mark(0, 0, W, h, e.get("id"))
        wave = (np.sin(np.arange(W) / W * 2 * np.pi * 1.25 + t * 1.6) * 0.0062 + np.sin(np.arange(W) / W * 2 * np.pi * 0.6 + 1.0) * 0.004) * H + h + 0.012 * H
        since, length = e["start"] + t - e.get("line0", e["start"]), e.get("line1", e["end"]) - e.get("line0", e["start"])
        first, last = since - t < 0.02, abs(e.get("line1", e["end"]) - e["end"]) < 0.02
        inn = glide(t / 0.55)
        out = smooth((t - (life - 0.36)) / 0.36) if last else 0.0  # a following picture slides over this one
        edge = int(W * inn)
        start = int(W * out)
        im = opaque(self.framed(e, W, h + int(0.03 * H), t, life))
        if im is not None and edge > start:
            slide = W - edge
            rows = np.arange(im.shape[0])[:, None] < wave[None, :]
            part = np.zeros((im.shape[0], W), bool)
            part[:, start:edge] = True
            src = np.roll(im, -slide, axis=1) if slide else im
            sel = rows & part
            frame[: im.shape[0]][sel] = src[sel]
        thick = 0.0105 * H
        # The red line crosses exactly once, from the first moment to the last, however many pictures follow each other.
        done = W * min(1.0, max(0.0, (since - 0.12) / max(0.3, length - 0.3)))
        y0, y1 = int(h - 0.02 * H), int(h + 0.05 * H)
        yy = np.arange(y0, y1)[:, None]
        cover = np.clip(thick / 2 + 0.7 - np.abs(yy - wave[None, :]), 0, 1).astype(np.float32)
        if first:
            cover[:, max(0, int(W * glide((t - 0.04) / 0.55))):] = 0
        cover[:, :start] = 0
        ink = np.where((np.arange(W) < done)[None, :, None], np.float32(RED), np.float32(WHITE)) * cover[..., None]
        paint(frame, ink, cover, 0, y0)

    def inset(self, frame, e, t):
        """Rounded photo card that slides up from below."""
        cw = min(1.0, max(0.2, float(e.get("cw") or 0.76)))
        ar = e.get("ar")  # width / height of a picture placed by hand; the client's own cards have one shape
        w, h = int(cw * self.W), int(cw * self.W / min(5.0, max(0.2, float(ar))) if ar else cw * 0.3224 * self.H)
        life = e["end"] - e["start"]
        im = self.framed(e, w, h, t, life)
        if im is None:
            return
        mask = im[..., 3].astype(np.float32) / 255 if im.shape[2] == 4 else self.round_mask(w, h, int(0.03 * self.W))
        x = float(e.get("cx") if e.get("cx") is not None else 0.5) * self.W - w / 2
        rest = float(e.get("cy") if e.get("cy") is not None else 0.7395) * self.H - h / 2
        self.mark(x, rest, x + w, rest + h, e.get("id"))
        away = self.H - rest
        y = rest + (1 - glide(t / 0.6)) * away + smooth((t - (life - 0.36)) / 0.36) * away
        ink = im[..., 2::-1].astype(np.float32) * mask[..., None]
        self.turned(frame, float(e.get("rot") or 0), x + w / 2, rest + h / 2, lambda f: paint(f, ink, mask, x, y))

    @lru_cache(maxsize=16)
    def round_mask(self, w, h, r):
        m = Image.new("L", (w * 2, h * 2), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), r * 2, fill=255)
        return np.asarray(m.resize((w, h), Image.LANCZOS)).astype(np.float32) / 255

    def follow(self, frame, e, t):
        """Blue FOLLOW button; the arrow comes in, clicks, and a grey FOLLOWED spreads from the click."""
        life = e["end"] - e["start"]
        g = min(4.0, max(0.2, float(e.get("size") or 1)))
        w, h = int(0.455 * self.W * g), int(0.079 * self.H * g)
        cx, cy = (0.5 + float(e.get("dx") or 0)) * self.W, (0.72 + float(e.get("dy") or 0)) * self.H
        self.mark(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, e.get("id"))
        pop = 0.72 + 0.28 * glide(t / 0.45)
        out = smooth((life - t) / 0.24)
        press = max(1.0, life - 0.75)
        spread = smooth((t - press) / 0.35)
        mask = self.round_mask(w, h, int(0.021 * self.W * g))
        yy, xx = np.mgrid[0:h, 0:w]
        circle = (np.hypot(xx - w * 0.52, yy - h * 0.55) < spread * w * 0.75)[..., None]
        blue, grey = self.button(w, h, self.pack["handles"]["follow"], (10, 142, 255)), self.button(w, h, self.pack["handles"]["followed"], (205, 205, 208))
        face = np.where(circle, grey, blue)
        if pop < 1:
            sw, sh = max(2, int(w * pop)), max(2, int(h * pop))
            face, mask = cv2.resize(face, (sw, sh)), cv2.resize(mask, (sw, sh))
        paint(frame, face * mask[..., None], mask, cx - mask.shape[1] / 2, cy - mask.shape[0] / 2, smooth(t / 0.22) * out)
        go = smooth((t - 0.35) / max(0.4, press - 0.5))
        ink, al = self.arrow(round(g, 2))
        paint(frame, ink, al, cx + (0.23 - 0.2 * go) * self.W * g, cy + (0.05 - 0.043 * go) * self.H * g, smooth(t / 0.25) * out)

    @lru_cache(maxsize=8)
    def button(self, w, h, text, color):
        im = Image.new("RGB", (w, h), color)
        f = ImageFont.truetype(os.path.join(clients.FONTS, "Inter-Bold.ttf"), max(8, int(h * 0.47)))
        ImageDraw.Draw(im).text((w / 2, h / 2), text, font=f, fill=WHITE, anchor="mm")
        return np.asarray(im).astype(np.float32)

    @lru_cache(maxsize=4)
    def arrow(self, g=1.0):
        s = 4  # drawn large, then reduced for smooth edges
        pts = [(0, 0), (0, 74), (17, 59), (29, 86), (42, 80), (30, 54), (53, 53)]
        im = Image.new("RGBA", (64 * s, 98 * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        p = [((x + 5) * s, (y + 5) * s) for x, y in pts]
        d.polygon(p, fill=(255, 255, 255, 255))
        d.line([*p, p[0], p[1]], fill=(30, 30, 30, 255), width=4 * s, joint="curve")
        return rgba(im.resize((max(4, int(76 * self.k * g)), max(6, int(116 * self.k * g))), Image.LANCZOS))

    @lru_cache(maxsize=4)
    def note(self, which):
        """A plain drawn banknote (not a real currency)."""
        im = Image.new("RGBA", (420, 180), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, 419, 179), 6, fill=(214, 224, 206, 255), outline=(92, 112, 92, 255), width=4)
        d.rectangle((14, 14, 405, 165), outline=(112, 138, 112, 255), width=3)
        d.ellipse((150, 24, 270, 156), fill=(178, 196, 172, 255), outline=(92, 112, 92, 255), width=3)
        f = ImageFont.truetype(self.font["Heavy"], 58)
        for xy in ((62, 48), (358, 132)):
            d.text(xy, "500", font=f, fill=(74, 98, 76, 255), anchor="mm")
        d.text((210, 90), "₹" if which else "500", font=ImageFont.truetype(os.path.join(clients.FONTS, "Inter-Bold.ttf"), 74 if which else 50), fill=(74, 98, 76, 255), anchor="mm")
        return np.asarray(im)

    @staticmethod
    def notes(life):
        """[(x, delay, speed, size, spin, phase)] of the falling banknotes."""
        rng, out = np.random.default_rng(7), []
        for _ in range(22):
            x, late, speed, size, spin, phase = rng.uniform(-0.1, 1.05), rng.uniform(0.15, max(0.3, life * 0.75)), rng.uniform(0.75, 1.25), rng.choice([0.7, 0.9, 1.1, 1.9], p=[0.35, 0.3, 0.2, 0.15]), rng.uniform(-2, 2), rng.uniform(0, 6)
            if 0.22 < x < 0.78:  # never across the speaker's face: notes fall along the sides, small ones may drift in
                x = x * 0.42 - 0.08 if x < 0.5 else 1.08 - (1 - x) * 0.42
            out.append(tuple(float(v) for v in (x, late, speed, size, spin, phase)))
        return out

    def money(self, frame, e, t):
        """Banknotes tumbling down in front of the shot."""
        for i, (x, late, speed, size, spin, phase) in enumerate(self.notes(e["end"] - e["start"])):
            s = t - late
            y = -0.15 + s * speed
            if s < 0 or y > 1.1:
                continue
            n = self.note(i % 2)
            z = size * 0.78 * self.k
            a, flip = phase + spin * s, math.cos(phase + s * 5)
            fx = 0.35 + 0.65 * abs(flip)
            c, sn = math.cos(a), math.sin(a)
            M2 = np.float32([[c * z, -sn * z * fx], [sn * z, c * z * fx]])
            side = int(470 * z) + 4
            M = np.c_[M2, np.float32([side / 2, side / 2]) - M2 @ np.float32([210, 90])]
            spr = cv2.warpAffine(n, M, (side, side), flags=cv2.INTER_AREA).astype(np.float32)
            if size > 1.5:
                spr = cv2.GaussianBlur(spr, (0, 0), 2.2 * self.k + 0.3)
            al = spr[..., 3] / 255
            shade = 0.72 + 0.28 * abs(flip)
            paint(frame, spr[..., :3] * al[..., None] * shade, al, x * self.W + math.sin(phase + s * 3) * 0.05 * self.W - side / 2, y * self.H - side / 2)

    def close(self):
        for kind, data in self.media.values():
            if kind == "clip":
                data.close()

    # ── camera ──
    def zoom_plan(self, elements, who=(), tmap=None):
        """(keys, moments) of the automatic zooms; see services/camera.py."""
        front = [e for e in elements if e["type"] in studio.FRONT or e["type"] == "follow" or (e["type"] == "media" and (e["layout"] == "behind" or is_back(e)))]
        return camera.plan(elements, self.seconds, front, who, tmap.to_source if tmap else lambda t: t)

    def zoom_at(self, keys, t):
        return camera.view(*keys, self.o, t)

    # ── one frame ──
    def draw(self, frame, t, elements, keys, matte):
        """`frame` is the graded picture; `matte(frame_time)` gives the person's coverage or None."""
        W, H = self.W, self.H
        now = [(e, t - e["start"]) for e in elements if e["start"] <= t < e["end"]]
        whole = sorted((x for x in now if x[0]["type"] == "media" and x[0]["layout"] == "full"), key=lambda x: int(x[0].get("line") or 0))
        full = next((x for x in reversed(whole) if x[0].get("track") != "video"), None)
        if full:
            im = opaque(self.framed(full[0], W, H, full[1], full[0]["end"] - full[0]["start"]))
            if im is not None:
                self.mark(0, 0, W, H, full[0].get("id"))
                frame = im.copy()
                if self.edges is not None:
                    frame = cv2.multiply(frame, self.edges8, scale=1 / 255)
                self.stamp(frame)
                return self.flash(frame, t, elements)
        back = [(e, s) for e, s in now if is_back(e)]
        # A clip on another video line takes the place of the main video; titles, pictures and logo stay on top of it
        covered = False
        for e, s in reversed(whole):
            im = opaque(self.framed(e, W, H, s, e["end"] - e["start"]))
            if im is not None:
                self.mark(0, 0, W, H, e.get("id"))
                frame, covered = im.copy(), True
                break
        raw = frame
        z, ox, oy = (1.0, 0.0, 0.0) if covered else self.zoom_at(keys, t)
        M = np.float32([[z, 0, ox * W], [0, z, oy * H]])
        if z != 1.0:
            frame = cv2.warpAffine(frame, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        if self.edges is not None:
            frame = cv2.multiply(frame, self.edges8, scale=1 / 255)
        else:
            frame = frame.copy()
        if back:
            for e, s in sorted(back, key=lambda x: x[0]["type"] != "media"):
                self.element(frame, e, s) if e["type"] != "media" else self.banner(frame, e, s) if e["layout"] == "behind" else self.inset(frame, e, s)
            person = None if covered else matte(t)
            if person is not None:
                low = max([self.boxes[e["id"]][3] for e, _ in back if e.get("id") in self.boxes and not e.get("rot") and not e.get("parts")] + [1.0 for e, _ in back if e.get("rot") or e.get("parts")] or [0.3])
                rows = min(H, int((low + 0.12) * H))  # nothing behind the speaker reaches lower than this
                need = min(H, int((rows / H - oy) / z * H) + 8)  # the same stretch before the camera moved in
                part = max(2, round(need / H * person.shape[0]))
                need = min(H, round(part / person.shape[0] * H))
                alpha, colour = cut_out(person[:part], raw[:need])
                if z != 1.0:
                    alpha, colour = (cv2.warpAffine(x, M, (W, rows), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) for x in (alpha, colour))
                k, colour = alpha[:rows, :, None], colour[:rows]
                if self.edges is not None:
                    colour = colour * self.edges[:rows]
                frame[:rows] = (frame[:rows] * (1 - k) + colour * k + 0.5).astype(np.uint8)
        for e, s in now:
            if e["type"] == "media" and e["layout"] == "card" and not is_back(e):
                self.inset(frame, e, s)
        for e, s in now:
            if e["type"] == "follow" or (e["type"] in studio.FRONT and not is_back(e)):
                if e.get("money"):
                    self.money(frame, e, s)
                self.element(frame, e, s)
        self.stamp(frame)
        return self.flash(frame, t, elements)

    def stamp(self, frame):
        if self.logo and self.o.get("logo"):
            ink, a = self.logo
            h, w = a.shape
            # logo_x / logo_y are the centre of the logo as a share of the frame
            x = float(self.o["logo_x"]) * self.W - w / 2 if self.o.get("logo_x") is not None else self.W * 0.965 - w
            y = float(self.o["logo_y"]) * self.H - h / 2 if self.o.get("logo_y") is not None else 0.034 * self.H
            self.mark(x, y, x + w, y + h, "logo")
            self.turned(frame, float(self.o.get("logo_rot") or 0), x + w / 2, y + h / 2, lambda f: paint(f, ink, a, x, y))

    def flash(self, frame, t, elements):
        """White flash when the full-screen clips hand back to the speaker, and into the contact card."""
        level = 0.0
        full = [e for e in elements if e["type"] == "media" and e["layout"] == "full" and e.get("file") and e.get("track") != "video"]
        for i, e in enumerate(full):
            if i + 1 < len(full) and full[i + 1]["start"] - e["end"] < 0.3:
                continue
            level = max(level, self.pulse(t - e["end"], 0.12, 0.3))
        if self.card is not None:
            level = max(level, self.pulse(t - self.seconds, 0.14, 0.4))
        if level <= 0:
            return frame
        return cv2.addWeighted(frame, 1 - level, np.full_like(frame, 255), level, 0)

    @staticmethod
    def pulse(d, rise, fall):
        return max(0.0, 1 + d / rise) if -rise < d <= 0 else max(0.0, 1 - d / fall) if 0 < d < fall else 0.0

    def end_frame(self, t):
        """Contact card: starts close and eases back to full view."""
        z = 1 + 0.17 * (1 - ease(t / 2.4))
        h, w = self.card.shape[:2]
        s = max(self.W / w, self.H / h) * z
        M = np.float32([[s, 0, self.W / 2 - s * w / 2], [0, s, self.H / 2 - s * h / 2]])
        im = cv2.warpAffine(self.card, M, (self.W, self.H), flags=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        level = self.pulse(t + 1e-6, 0.14, 0.4)
        return cv2.addWeighted(im, 1 - level, np.full_like(im, 255), level, 0) if level > 0 else im


# ───────────────────────────── people cut-out ─────────────────────────────
MATTE_SIDE = 1280  # longest side the person is cut out at


def cut_out(matte, frame):
    """
    (coverage 0…1, colours) of the speaker at the size of `frame`. The matte is smaller than the picture, so its edge is
    guided by the picture itself, which brings back single hairs; and the old background is taken out of the
    half-transparent edge, which is what leaves a pale outline in cheap cut-outs.
    """
    H, W = frame.shape[:2]
    small = matte.astype(np.float32) / 255
    h, w = small.shape
    guide = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
    g = cv2.resize(guide, (w, h), interpolation=cv2.INTER_AREA)
    k = (max(3, round(w / 48) | 1),) * 2
    mean = lambda x: cv2.blur(x, k)  # noqa: E731
    mg, ms = mean(g), mean(small)
    a = (mean(g * small) - mg * ms) / (mean(g * g) - mg * mg + 4e-4)
    b = mean(ms - a * mg)
    grow = lambda x: cv2.resize(x, (W, H), interpolation=cv2.INTER_LINEAR)  # noqa: E731
    fine, plain = np.clip(grow(mean(a)) * guide + grow(b), 0, 1), grow(small)
    edge = grow(1 - np.abs(2 * cv2.blur(small, (5, 5)) - 1) ** 6)  # inside and outside stay as the matte has them
    alpha = np.clip((plain + (fine - plain) * edge - 0.06) / 0.88, 0, 1)
    tiny = (max(2, W // 4), max(2, H // 4))
    sure = cv2.resize(alpha, tiny, interpolation=cv2.INTER_AREA) ** 4 + 1e-4
    blur = lambda x: cv2.GaussianBlur(x, (0, 0), max(1.5, W / 270))  # noqa: E731
    inner = grow(blur(cv2.resize(frame, tiny, interpolation=cv2.INTER_AREA).astype(np.float32) * sure[..., None]) / blur(sure)[..., None])
    own = (alpha * alpha)[..., None]
    return alpha, frame * own + inner * (1 - own)

_matting = threading.Lock()  # one cut-out at a time: it uses most of the processor and writes one file


def person_mattes(video, ranges, fps, cache, progress=None):
    with _matting:
        return _person_mattes(video, ranges, fps, cache, progress)


def _person_mattes(video, ranges, fps, cache, progress):
    """{frame number: small uint8 matte} for the frames that need one; kept next to the cut for the next render."""
    import onnxruntime as ort
    have = {}
    if os.path.exists(cache):
        try:
            with open(cache, "rb") as f:
                have = pickle.load(f)  # written by this function only
        except Exception:
            have = {}
    need = [(max(0, int(a * fps) - int(0.4 * fps)), int(b * fps) + 2) for a, b in ranges]
    todo = [(a, b) for a, b in need if any(n not in have for n in range(a + int(0.4 * fps), b - 2))]
    if todo:
        roto.ensure_model()
        info = get_video_info(video)
        k = min(1.0, MATTE_SIDE / max(info["width"], info["height"]))
        w, h = (max(2, round(v * k / 2) * 2) for v in (info["width"], info["height"]))
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, (os.cpu_count() or 4) * 2 // 3)
        net = ort.InferenceSession(roto.MODEL_PATH, opts, providers=["CPUExecutionProvider"])
        ratio, total, done = np.array([min(1.0, 512 / max(w, h))], np.float32), sum(b - a for a, b in todo), 0
        for a, b in todo:
            p = stop.watch(subprocess.Popen([get_ffmpeg_bin(), "-v", "error", "-ss", f"{a / fps:.4f}", "-i", video, "-frames:v", str(b - a), "-vf",
                                             f"scale={w}:{h}:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE))
            state = [np.zeros([1, 1, 1, 1], np.float32)] * 4
            for n in range(a, b):
                raw = p.stdout.read(w * h * 3)
                if len(raw) < w * h * 3:
                    break
                src = np.frombuffer(raw, np.uint8).reshape(h, w, 3).transpose(2, 0, 1)[None].astype(np.float32) / 255
                _, pha, *state = net.run(None, {"src": src, "r1i": state[0], "r2i": state[1], "r3i": state[2], "r4i": state[3], "downsample_ratio": ratio})
                have[n] = cv2.imencode(".png", (np.clip((pha[0, 0] - 0.08) / 0.84, 0, 1) * 255 + 0.5).astype(np.uint8))[1].tobytes()
                done += 1
                if progress and done % 5 == 0:
                    progress(done / total)
            p.stdout.close()
            p.wait()
            stop.check()  # a cancelled one is not complete and must not be kept
        with open(cache + ".tmp", "wb") as f:
            pickle.dump(have, f)
        os.replace(cache + ".tmp", cache)
    return have


def seen_people(video, report=lambda f: None):
    """Where the heads are, or [] when that cannot be found out: the zooms then go to the middle, as they always did."""
    try:
        return camera.people(video, report)
    except Exception as e:  # a missing model or an odd file must not cost the edit
        print(f"[camera] {str(e)[:160]}")
        return []


def grade_filter(pack, options):
    cube = os.path.join(pack["path"], "grade.cube")
    if not options.get("grade") or not os.path.isfile(cube):
        return ""
    return ",lut3d=file='" + cube.replace("\\", "/").replace(":", "\\:") + "':interp=trilinear"


def still(p, video, tmap, t, W=540):
    """
    One finished frame at time t of the edited video as JPEG bytes, with the boxes of everything movable in it.
    It is drawn by the same code as the export, so a drag in the editor shows its true result at once.
    """
    pack = clients.load(p["client"])
    info = get_video_info(video)
    H = round(W * info["height"] / info["width"] / 2) * 2
    st = Studio(pack, p.get("options"), W, H, info["fps"], tmap.duration)
    if t >= tmap.duration - 0.02 and st.card is not None:
        frame = st.end_frame(max(0.0, t - tmap.duration))
        return cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes(), {}
    n = max(0, min(tmap.frames - 1, int(t * info["fps"] + 1e-6)))
    t = n / info["fps"]
    elements = studio.timed(p["plan"], p["words"], tmap)
    raw = subprocess.run([get_ffmpeg_bin(), "-v", "error", "-ss", f"{t:.4f}", "-i", video, "-frames:v", "1", "-vf",
                          f"scale={W}:{H}:flags=area,format=gbrp{grade_filter(pack, st.o)}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    if len(raw) < W * H * 3:
        raise ValueError("That moment could not be read.")

    def matte(_):
        cache = os.path.splitext(video)[0] + ".people"
        got = person_mattes(video, [(max(0.0, t - 0.1), t + 0.02)], info["fps"], cache)
        data = got.get(n) or got.get(n - 1) or got.get(n + 1)
        return cv2.imdecode(np.frombuffer(data, np.uint8), 0) if data else None
    frame = st.draw(np.frombuffer(raw, np.uint8).reshape(H, W, 3), t, elements, st.zoom_plan(elements, seen_people(video), tmap), matte)
    st.close()
    return cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes(), {k: [round(v, 4) for v in b] for k, b in st.boxes.items() if k and "/" not in k}


# ───────────────────────────── live editing ─────────────────────────────
# The editor plays one clean video and lays everything else over it by itself, so a moved title is right at once.
# The lettering still comes from the drawing code above: every title is sent as a sheet of its own animation frames.

_sheets, _sheets_lock = OrderedDict(), threading.Lock()  # name → PNG / JPEG bytes


def sheet(name):
    with _sheets_lock:
        return _sheets.get(name, (None, None))[0]


def _keep(name, make):
    """make() → (bytes, extra), remembered under `name`. Returns extra."""
    with _sheets_lock:
        if name in _sheets:
            _sheets.move_to_end(name)
            return _sheets[name][1]
    got = make()
    with _sheets_lock:
        _sheets[name] = got
        while len(_sheets) > 240:
            _sheets.popitem(last=False)
    return got[1]


def _png(ink, alpha):
    """Premultiplied RGB ink → PNG with ordinary transparency."""
    a = np.clip(alpha, 0, 1)
    rgb = np.clip(ink / np.maximum(a, 1e-4)[..., None], 0, 255)
    return cv2.imencode(".png", np.dstack([rgb[..., ::-1], a * 255]).round().astype(np.uint8), [cv2.IMWRITE_PNG_COMPRESSION, 1])[1].tobytes()


def _animate(st, e, part, first, last, fps, resting_only=False):
    """(PNG sheet, {"frames": index per video frame, "cells": [sx, sy, w, h, x, y], "box"}) of one part of a title at its original place."""
    st = copy.copy(st)  # several parts are drawn at the same time
    st.boxes, st.sheets, st.depth, st.only = {}, [], 0, part or None
    sizes = {k: {"size": q.get("size"), "font": q.get("font"), "em": q.get("em")} for k, q in (e.get("parts") or {}).items()}
    e = {**e, "dx": 0, "dy": 0, "rot": 0, "parts": sizes}
    life = e["end"] - e["start"]
    layer, cells, order, seen = Layer(st.W, st.H), [], [], {}
    # Once every letter has arrived nothing changes until the title leaves, so that stretch is drawn once.
    still_from = max([0.0, *(ln["at"] - e["start"] for ln in e.get("lines") or [])]) + 1.02
    still_to = life - 0.5 if e["type"] != "follow" and part != "hands" else 0.0
    held = None
    rest = max(0.0, min(still_from, life - 0.5) if e["type"] != "specs" else max(life * 0.5, min(still_from, life - 0.12)))
    for n in range(first, last) if not resting_only else (None,):
        t = rest if n is None else n / fps - e["start"]
        resting = still_from <= t <= still_to
        if resting and held is not None:
            order.append(held)
            continue
        layer.clear()
        st.element(layer, e, t)
        got = layer.cut()
        if got is None:
            order.append(-1)
            continue
        ink, alpha, x, y = got
        rows, cols = np.flatnonzero(alpha.max(axis=1) > 0.004), np.flatnonzero(alpha.max(axis=0) > 0.004)
        if not len(rows):
            order.append(-1)
            continue
        a, b, c, d = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
        ink, alpha = ink[a:b, c:d].copy(), alpha[a:b, c:d].copy()
        mark = hashlib.md5(np.round(alpha * 255).astype(np.uint8).tobytes() + np.round(ink).astype(np.uint8).tobytes() + f"{x + c},{y + a}".encode()).digest()
        if mark not in seen:
            seen[mark] = len(cells)
            cells.append((ink, alpha, int(x + c), int(y + a)))
        order.append(seen[mark])
        if resting:
            held = order[-1]
    # The box for the handles: the finished title, just before it leaves.
    name = f"{e.get('id')}/{part}" if part else e.get("id")
    st.boxes.pop(name, None)
    st.element(layer, e, rest)
    box = st.boxes.get(name, [0.3, 0.7, 0.7, 0.8])
    # Shelf packing, one pixel apart
    width, x, y, tall, spots = max([2048, *(c[1].shape[1] + 2 for c in cells)]), 0, 0, 0, []
    for _, alpha, *_ in cells:
        h, w = alpha.shape
        if x + w + 1 > width:
            x, y, tall = 0, y + tall + 1, 0
        spots.append((x, y))
        x, tall = x + w + 1, max(tall, h)
    ink, alpha = np.zeros((y + tall + 1, width, 3), np.float32), np.zeros((y + tall + 1, width), np.float32)
    for (i, a, *_), (sx, sy) in zip(cells, spots):
        ink[sy:sy + a.shape[0], sx:sx + a.shape[1]] = i
        alpha[sy:sy + a.shape[0], sx:sx + a.shape[1]] = a
    return _png(ink, alpha), {"frames": order * (last - first) if resting_only else order, "box": [round(float(v), 4) for v in box],
                              "cells": [[sx, sy, a.shape[1], a.shape[0], cx, cy] for (_, a, cx, cy), (sx, sy) in zip(cells, spots)]}


@lru_cache(maxsize=64)
def look_card(client, name):
    """A small picture of a look for the buttons that choose it: a model name and a two-line title, for they can differ."""
    pack = clients.load(client)
    st = Studio(pack, {"look": name}, 540, 960, 30.0, 3.0)
    layer = Layer(st.W, st.H)
    st.title(layer, {"id": "x", "type": "pair", "top": "Namma Store", "bottom": "Super Offer", "start": 0.0, "end": 2.4}, 1.4)
    st.title(layer, {"id": "m", "type": "model", "text": "M1 Max", "start": 0.0, "end": 2.4, "dy": -0.055, "size": 0.72}, 1.4)
    ink, alpha, *_ = layer.cut()
    rows, cols = np.flatnonzero(alpha.max(axis=1) > 0.03), np.flatnonzero(alpha.max(axis=0) > 0.03)
    return _png(ink[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1], alpha[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1])


def _name(*parts):
    return hashlib.md5(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:20]


@lru_cache(maxsize=8)
def _shape(video, changed):
    return get_video_info(video)


@lru_cache(maxsize=8)
def _file(path, changed, width):
    """A brand file as BGR (width None) or as premultiplied ink and alpha at that width."""
    if width is None:
        return cv2.imread(path)
    im = Image.open(path).convert("RGBA")
    return rgba(im.resize((width, max(1, int(im.height * width / im.width))), Image.LANCZOS))


def layers(p, video, tmap, quick=False):
    """
    Everything the editor needs to draw the plan live over the clean video. Unchanged titles are not drawn again.
    `quick` sends new lettering without its animation, so typing shows at once; "complete" is then False.
    """
    pack, info = clients.load(p["client"]), _shape(video, os.path.getmtime(video))
    W, fps = 720, info["fps"]
    H = round(W * info["height"] / info["width"] / 2) * 2
    st = Studio(pack, p.get("options"), W, H, fps, tmap.duration)
    elements, out, complete = studio.timed(p["plan"], p["words"], tmap), [], True
    fonts, work = [os.path.getmtime(f) for f in st.font.values()], []
    for e in elements:
        first, last = math.ceil(e["start"] * fps - 1e-6), math.ceil(e["end"] * fps - 1e-6)
        item = {k: e.get(k) for k in ("id", "type", "start", "end", "line0", "line1")}
        item.update(first=first, anchor=st.anchor(e))
        if e["type"] == "media":
            item["spoken"] = e.get("spoken")
        else:
            look = {k: e.get(k) for k in ("type", "top", "bottom", "text", "thin", "red", "rise", "size", "split")}
            look["style"] = title_looks.chosen(e, st.o)
            if e.get("gap"):
                look["gap"] = e["gap"]
            look["place"] = st.anchor(e)  # the only thing "behind" changes about the lettering itself
            lines = [(ln["text"], round(ln["at"] - e["start"], 3)) for ln in e.get("lines") or []]
            item["parts"] = []
            chosen_fonts = [{k: q.get("font") for k, q in (e.get("parts") or {}).items() if q.get("font")}, pack.get("title_fonts")]
            stressed = {k: q["em"] for k, q in (e.get("parts") or {}).items() if q.get("em") is not None}
            if stressed:
                chosen_fonts.append(stressed)
            for part in parts_of(e):
                own = float(((e.get("parts") or {}).get(part) or {}).get("size") or 1)
                name = _name(p["client"], fonts, W, H, fps, st.o.get("spec_style"), look, lines, chosen_fonts, part, own, round(first / fps - e["start"], 4), round(e["end"] - e["start"], 4)) + ".png"
                bare = quick and sheet(name) is None
                if bare:
                    name, complete = "rest-" + name, False
                piece = {"key": part, "url": f"/api/client-sheet/{name}", "grow": float(e.get("size") or 1), "size": float(e.get("size") or 1) * own}
                item["parts"].append(piece)
                work.append((piece, name, e, part, first, last, bare))
            if e.get("money"):
                item["money"] = [[round(v, 4) for v in n] for n in st.notes(e["end"] - e["start"])]
        out.append(item)

    def draw(job):
        piece, name, e, part, first, last, bare = job
        piece.update(_keep(name, lambda: _animate(st, e, part, first, last, fps, bare)))
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(draw, work))

    def picture(name, make):
        _keep(name, lambda: (make(), None))
        return f"/api/client-sheet/{name}"

    def logo():
        big = Studio._image(st, "logo.png", 0.9)
        return _png(*big)

    def note(i):
        n = st.note(i)
        return cv2.imencode(".png", cv2.cvtColor(n, cv2.COLOR_RGBA2BGRA))[1].tobytes()
    keys, moments = st.zoom_plan(elements, seen_people(video), tmap)
    base = [p["client"], W, H]
    mark = os.path.join(pack["path"], "logo.png")
    result = {
        "complete": complete, "W": W, "H": H, "fps": fps, "frames": tmap.frames, "duration": tmap.duration, "elements": out, "zoom": keys, "moments": moments,
        "back": [[max(0, int(e["start"] * fps) - 1), int(e["end"] * fps) + 2] for e in elements if is_back(e)],
        "card_seconds": float(pack.get("endcard_seconds", 3.6)) if st.card is not None else 0.0,
        "logo": {"url": picture(_name("logo", base, os.path.getmtime(mark)) + ".png", logo), "ratio": st.logo[1].shape[0] / st.logo[1].shape[1]} if st.logo else None,
        "edges": None, "card": None,
        "notes": [picture(_name("note", i) + ".png", lambda i=i: note(i)) for i in (0, 1)] if any(e.get("money") for e in elements) else [],
    }
    if st.edges is not None:
        def shade():
            return cv2.imencode(".png", np.dstack([np.zeros((H, W, 3), np.uint8), np.round((1 - st.edges[..., 0]) * 255).astype(np.uint8)]))[1].tobytes()
        result["edges"] = picture(_name("edges", base) + ".png", shade)
    if st.card is not None:
        def poster():
            k = min(1.0, 900 / st.card.shape[1])
            return cv2.imencode(".jpg", cv2.resize(st.card, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tobytes()
        result["card"] = picture(_name("card", base, st.card.shape) + ".jpg", poster)
    return result


def plate(p, video, out_path, tmap, options, report=lambda s, f: None):
    """The clean video under the live layers: the cut with its colours, plus still seconds at the end for the contact card."""
    pack, info = clients.load(p["client"]), get_video_info(video)
    W = 720
    H = round(W * info["height"] / info["width"] / 2) * 2
    extra, total = float(pack.get("endcard_seconds", 3.6)), tmap.duration
    part = f"{out_path}.{uuid.uuid4().hex[:8]}.part.mp4"  # a name of its own, so nothing else can write into it
    cmd = [get_ffmpeg_bin(), "-y", "-v", "error", "-progress", "pipe:1", "-i", video, "-vf",
           f"scale={W}:{H}:flags=area,format=gbrp{grade_filter(pack, options)},tpad=stop_mode=clone:stop_duration={extra},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
           "-map", "0:v:0", "-map", "0:a:0?", "-af", "apad", "-t", f"{total + extra:.4f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-g", "10", "-bf", "0",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", part]
    try:
        with open(part + ".log", "wb") as log:
            run = stop.watch(subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=log))
            for line in run.stdout:
                if line.startswith(b"out_time_us=") and line.strip()[12:].isdigit():
                    report("Preparing the live preview", min(1.0, int(line.strip()[12:]) / 1e6 / (total + extra)))
            code = run.wait()
        stop.check()
    except stop.Stopped:
        run.wait()
        for name in (part, part + ".log"):
            if os.path.exists(name):
                os.remove(name)
        raise
    with open(part + ".log", encoding="utf-8", errors="ignore") as f:
        detail = f.read()[-400:]
    os.remove(part + ".log")
    # Looked through once before anyone gets to see it: a damaged preview would simply not play.
    if code == 0 and not detail.strip():
        code = len(subprocess.run([get_ffmpeg_bin(), "-v", "error", "-i", part, "-map", "0:v:0", "-f", "null", "-"], capture_output=True).stderr)
    if code != 0:
        if os.path.exists(part):
            os.remove(part)
        raise RuntimeError(f"Could not prepare the live preview. {detail or 'The new file was damaged; please try again.'}")
    for wait in range(12):
        try:
            os.replace(part, out_path)
            return
        except PermissionError:  # Windows: the browser still holds the old file for a moment
            if wait == 11:
                os.remove(part)
                raise RuntimeError("The old preview is still in use. Reload the page and try again.") from None
            time.sleep(0.4)


_edges, _edges_lock = OrderedDict(), threading.Lock()


def people(video, ranges, pack=None, options=None):
    """{frame: base64 WebP: the speaker's coverage as transparency, clean edge colours underneath} for the frames already cut out."""
    try:
        with open(os.path.splitext(video)[0] + ".people", "rb") as f:
            have = pickle.load(f)  # written by person_mattes only
    except (OSError, EOFError, pickle.UnpicklingError):
        return {}
    info = _shape(video, os.path.getmtime(video))
    W = 540
    H = round(W * info["height"] / info["width"] / 2) * 2
    grade, fps = grade_filter(pack, options or {}) if pack else "", info["fps"]
    out, todo = {}, []
    for a, b in ranges:
        wanted = [n for n in range(int(a), min(int(b), int(a) + 1800)) if n in have]
        for n in wanted:
            with _edges_lock:
                if (video, grade, n) in _edges:
                    out[n] = _edges[video, grade, n]
        missing = [n for n in wanted if n not in out]
        if missing:
            todo.append((missing[0], missing[-1] + 1))

    def draw(job):
        n, raw = job
        alpha, colour = cut_out(cv2.imdecode(np.frombuffer(have[n], np.uint8), 0), np.frombuffer(raw, np.uint8).reshape(H, W, 3))
        ok, data = cv2.imencode(".webp", np.dstack([colour, alpha * 255]).round().astype(np.uint8), [cv2.IMWRITE_WEBP_QUALITY, 80])
        return n, base64.b64encode(data.tobytes()).decode()
    for a, b in todo:
        read = subprocess.Popen([get_ffmpeg_bin(), "-v", "error", "-ss", f"{a / fps:.4f}", "-i", video, "-frames:v", str(b - a), "-vf",
                                 f"scale={W}:{H}:flags=area,format=gbrp{grade}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
        with ThreadPoolExecutor(5) as pool:
            jobs = []
            for n in range(a, b):
                raw = read.stdout.read(W * H * 3)
                if len(raw) < W * H * 3:
                    break
                if n in have:
                    jobs.append(pool.submit(draw, (n, raw)))
            read.stdout.close()
            read.wait()
            for job in jobs:
                n, data = job.result()
                out[n] = data
                with _edges_lock:
                    _edges[video, grade, n] = data
                    while len(_edges) > 1500:
                        _edges.popitem(last=False)
    return out


def opaque(im):
    """A picture that fills the frame has nothing to look through to: what is clear in it becomes white."""
    if im is None or im.shape[2] == 3:
        return im
    a = im[..., 3:].astype(np.float32) / 255
    return (im[..., :3] * a + 255 * (1 - a) + 0.5).astype(np.uint8)


@lru_cache(maxsize=256)
def _see_through(path):
    try:
        with Image.open(path) as im:
            return im.mode in ("RGBA", "LA", "PA", "P") and im.convert("RGBA").getextrema()[3][0] < 250
    except (OSError, ValueError):
        return False


def proxy(pack, name, folder, seconds=120):
    """A small copy of a library picture or clip that every browser can show, with the colours of the export."""
    path = clients.media_path(pack, name)
    if not path:
        return None
    moving = os.path.splitext(path)[1].lower() in MOVING
    out = os.path.join(folder, f"proxy_{_name('v3', path, os.path.getmtime(path), os.path.getsize(path))}.{'mp4' if moving else 'png' if _see_through(path) else 'jpg'}")
    if os.path.isfile(out):
        return out
    part = f"{out}.{threading.get_ident()}{os.path.splitext(out)[1]}"
    if moving:
        from services.cutter import tone_map
        info = get_video_info(path)
        subprocess.run([get_ffmpeg_bin(), "-y", "-v", "error", "-t", str(seconds), "-i", path, "-an", "-vf",
                        f"{_untagged(path, info)}scale='if(gt(iw,ih),-2,min(720,iw))':'if(gt(iw,ih),min(720,ih),-2)':flags=lanczos{tone_map(info.get('transfer', '')) or ':out_color_matrix=bt709'},format=yuv420p,setsar=1,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-g", "8", "-bf", "0", "-movflags", "+faststart", part], check=True, capture_output=True)
    else:
        im = Image.open(path)
        clear = out.endswith(".png")
        im = im.convert("RGBA" if clear else "RGB")
        im.thumbnail((1600, 1600), Image.LANCZOS)
        im.save(part, **({} if clear else {"quality": 90}))
    try:
        os.replace(part, out)
    except PermissionError:  # somebody else finished the same copy first and it is being played already
        os.remove(part)
    return out


# ───────────────────────────── whole video ─────────────────────────────

@lru_cache(maxsize=1)
def _chip_encoder():
    """True when the graphics chip can write H.264: twice as fast as the processor here, at the same or better quality."""
    try:
        return subprocess.run([get_ffmpeg_bin(), "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=640x360:r=30:d=0.3", "-vf", "format=nv12", "-c:v", "h264_qsv",
                               "-global_quality", "20", "-f", "null", "-"], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def render(p, video, out_path, tmap, quality="full", report=lambda s, f: None, source=None, sound=None):
    """
    Renders project `p` (with its plan). quality: "draft" (540 wide), "full" (1080 wide) or "4k" (as large as it was filmed, read
    from the original recording). The finished video moves at 60 frames a second, so lettering and camera glide even over 30 fps footage.
    """
    pack = clients.load(p["client"])
    info = get_video_info(video)
    W = {"draft": 540, "4k": min(2160, p.get("width") or info["width"])}.get(quality, min(1080, info["width"]))
    if quality == "4k" and not (source and os.path.isfile(source)):
        W = min(1080, info["width"])
    big = W > info["width"]
    H = round(W * info["height"] / info["width"] / 2) * 2
    fps, total = info["fps"], tmap.frames
    twice = 2 if quality != "draft" and fps <= 31 else 1
    elements = studio.timed(p["plan"], p["words"], tmap)
    st = Studio(pack, p.get("options"), W, H, fps, tmap.duration)
    keys = st.zoom_plan(elements, seen_people(video), tmap)
    behind = [(e["start"], e["end"]) for e in elements if is_back(e)]
    mattes = person_mattes(video, behind, fps, os.path.splitext(video)[0] + ".people", lambda f: report("Cutting out the person", 0.4 * f)) if behind else {}

    def matte(t):
        n = int(t * fps + 1e-3)
        data = mattes.get(n) or mattes.get(n - 1) or mattes.get(n + 1)
        return cv2.imdecode(np.frombuffer(data, np.uint8), 0) if data else None

    def moving(t):
        """False while the picture between two video frames is the same: then it is drawn once and shown twice."""
        a, b = t - 0.02, t + 1 / fps + 0.02
        if any(e["start"] < b and e["end"] > a - 0.5 for e in elements) or b > tmap.duration - 0.2:
            return True
        return st.zoom_at(keys, t) != st.zoom_at(keys, t + 0.5 / fps)

    grade = grade_filter(pack, st.o)
    card_frames = int(round(float(pack.get("endcard_seconds", 3.6)) * fps * twice)) if st.card is not None else 0
    script = out_path + ".filter.txt"
    if big:
        from services import reel
        with open(script, "w", encoding="ascii") as f:
            inputs, graph = reel.whole_picture(p, os.path.dirname(source), max(W, H), (W, H))
            f.write(f"{graph};[cut]format=gbrp{grade}[v]")
        reading = [*inputs, "-/filter_complex", script, "-map", "[v]"]
    else:
        reading = ["-i", video, "-vf", f"scale={W}:{H}:flags=lanczos,format=gbrp{grade}"]
    read = subprocess.Popen([get_ffmpeg_bin(), "-v", "error", *reading, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    log, chip = open(out_path + ".log", "wb"), quality != "draft" and _chip_encoder()
    write = subprocess.Popen([get_ffmpeg_bin(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", f"{fps * twice:.6f}", "-i", "-",
                              "-i", video, "-map", "0:v", "-map", "1:a?", "-af", ",".join(x for x in (lanes.sound_filter(sound, tmap.duration), "apad") if x), "-shortest", "-vf", f"scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd,format={'nv12' if chip else 'yuv420p'}",
                              *(["-c:v", "h264_qsv", "-preset", "medium" if big else "slow", "-global_quality", "20" if big else "19", "-g", "60"] if chip else
                                ["-c:v", "libx264", "-preset", "veryfast" if quality == "draft" or big else "fast",
                                 "-crf", "24" if quality == "draft" else "17" if big else "16", "-g", "15" if quality == "draft" else "60"]),
                              "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-c:a", "aac", "-b:a", "256k",
                              "-movflags", "+faststart", out_path], stdin=subprocess.PIPE, stderr=log)
    lo, desks = 0.4 if behind else 0.02, threading.local()

    def desk():
        """Every worker draws with its own notes; fonts, clips and brand pictures are shared."""
        if not hasattr(desks, "st"):
            desks.st = copy.copy(st)
            desks.st.boxes, desks.st.sheets, desks.st.depth = {}, [], 0
        return desks.st

    def draw(raw, n):
        base, t = np.frombuffer(raw, np.uint8).reshape(H, W, 3), n / fps
        first = desk().draw(base, t, elements, keys, matte).tobytes()
        if twice == 1:
            return (first,)
        return first, desk().draw(base, t + 0.5 / fps, elements, keys, matte).tobytes() if moving(t) else first
    queue, workers = [], 3 if big else 4
    pool = ThreadPoolExecutor(workers)
    try:
        done = 0

        def deliver():
            nonlocal done
            for one in queue.pop(0).result():
                write.stdin.write(one)
            done += 1
            if done % 5 == 0:
                report("Drawing the edit", lo + (0.96 - lo) * done / total)
        for n in range(total):
            raw = read.stdout.read(W * H * 3)
            if len(raw) < W * H * 3:
                break
            queue.append(pool.submit(draw, raw, n))
            if len(queue) >= workers * 2:
                deliver()
        while queue:
            deliver()
        for n in range(card_frames):
            queue.append(pool.submit(lambda t: (st.end_frame(t).tobytes(),), n / (fps * twice)))
            if len(queue) >= workers * 2:
                write.stdin.write(queue.pop(0).result()[0])
        while queue:
            write.stdin.write(queue.pop(0).result()[0])
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
        read.stdout.close()
        read.kill()
        st.close()
        try:
            write.stdin.close()
        except OSError:
            pass
        code = write.wait()
        log.close()
        if os.path.exists(script):
            os.remove(script)
    with open(out_path + ".log", encoding="utf-8", errors="ignore") as f:
        detail = f.read()[-500:]
    os.remove(out_path + ".log")
    if code != 0:
        raise RuntimeError(f"Could not write the client edit: {detail}")
    return elements
