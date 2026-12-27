"""
REELIX — light and movement between clips: film burn, light leak, glare, film roll, whip, spin, glitch; and how one clip comes in or goes out.

Everything is computed here, frame by frame, from noise and light; no stock footage. The light is made small and softly enlarged, so the
preview and the 4K export show the very same burn. Pictures are BGR, uint8. `t` runs from 0 to 1 over a transition; for one clip alone
`k` says how far it still is from its normal picture: 1 = not there yet (or gone), 0 = as it is.
"""

import math

import cv2
import numpy as np

JOINS = ("burn", "gold", "leak", "glare", "roll", "whip", "spin", "glitch")
MOVES = ("fade", "burn", "gold", "leak", "glare", "flash", "zoomin", "zoomout", "left", "right", "up", "down", "spin", "blur", "shake", "glitch")

LOW = 160  # width the light is computed at


def _smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _hill(t, wide=1.0):
    """0 at both ends, 1 in the middle."""
    return math.sin(math.pi * min(1.0, max(0.0, t))) ** (1 / wide)


_kept = {}


def _noise(seed, w, h, cells):
    """Soft clouds between 0 and 1 that can be scrolled round without a seam."""
    key = (seed, w, h, cells)
    if key not in _kept:
        rng, total, weight = np.random.default_rng(seed), np.zeros((h, w), np.float32), 1.0
        for k in range(4):
            c = cells * 2 ** k
            r = max(2, round(c * h / w))
            grid = np.pad(rng.random((r, c), np.float32), 2, mode="wrap")
            big = cv2.resize(grid, (round((c + 4) * w / c), round((r + 4) * h / r)), interpolation=cv2.INTER_CUBIC)
            y, x = round(2 * h / r), round(2 * w / c)
            total += weight * big[y:y + h, x:x + w]
            weight *= 0.5
        lo, hi = np.percentile(total, (1, 99))
        if len(_kept) > 60:
            _kept.clear()
        _kept[key] = np.clip((total - lo) / (hi - lo), 0, 1)
    return _kept[key]


def _scroll(img, dx, dy):
    """The clouds moved by shares of their size, smoothly."""
    h, w = img.shape
    return cv2.warpAffine(img, np.float32([[1, 0, (dx % 1) * w], [0, 1, (dy % 1) * h]]), (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)


def _ramp(stops):
    """Colours (r, g, b) along 0…1 as a table for heat of 0…255."""
    x = np.linspace(0, 1, 256)
    at = [s[0] for s in stops]
    return np.stack([np.interp(x, at, [s[1][c] for s in stops]) for c in (2, 1, 0)], 1).astype(np.float32)


# Film that is burnt by light: black, deep red, orange, yellow, and white where nothing of the picture is left
BURN = _ramp([(0, (0, 0, 0)), (0.16, (46, 2, 0)), (0.36, (176, 20, 0)), (0.56, (255, 66, 2)), (0.76, (255, 134, 18)), (0.91, (255, 208, 92)), (1, (255, 250, 228))])
GOLD = _ramp([(0, (0, 0, 0)), (0.2, (58, 22, 2)), (0.42, (190, 92, 14)), (0.62, (255, 168, 52)), (0.82, (255, 226, 150)), (1, (255, 253, 242))])


def _grid(w, h):
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    return x / w, y / h


def _heat(seed, w, h, amount, t):
    """Where the film burns: it eats in from one side and a corner, in tongues that keep moving. `amount` 0…1 covers nothing … everything."""
    side = 1 if seed % 2 else -1
    x, y = _grid(w, h)
    along = x if side > 0 else 1 - x
    tongues = _scroll(_noise(seed, w, h, 2), side * 0.55 * t, 0.35 * t)
    fine = _scroll(_noise(seed + 1, w, h, 5), side * 0.9 * t, -0.5 * t)
    corner = np.sqrt(((1 - along) * 0.9) ** 2 + ((y - (0.15 if seed % 3 else 0.85)) * 0.75) ** 2)
    depth = np.minimum((1 - along) * 1.05, corner)  # 0 at the edge that is hit first
    return np.clip((amount * 1.95 - depth - 0.1) * 0.86 + (tongues - 0.55) * 0.85 * (0.35 + amount) + (fine - 0.5) * 0.2 * amount, 0, 1)


def _grain(img, n, strong):
    """Film grain, another cut-out of the same sheet on every frame."""
    strong = round(strong)
    if strong < 1:
        return img
    if ("grain", strong) not in _kept:
        g = np.random.default_rng(7).standard_normal((1280, 1280)).astype(np.float32) * strong
        g = cv2.merge([g, g, g])
        _kept["grain", strong] = [np.tile(np.clip(x, 0, 255).astype(np.uint8), (4, 3, 1)) for x in (g, -g)]
    h, w = img.shape[:2]
    y, x = (n * 397) % 1200, (n * 571) % 1200
    more, less = (part[y:y + h, x:x + w] for part in _kept["grain", strong])
    return cv2.subtract(cv2.add(img, more), less) if more.shape == img.shape else img


def _large(small, w, h):
    small = np.clip(small, 0, 255).astype(np.uint8)
    return cv2.resize(cv2.resize(small, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC), (w, h), interpolation=cv2.INTER_LINEAR)


def _lit(img, light, gain, n, grain=0.0, eaten=None):
    """
    The picture overexposed by `gain` with `light` (small, 0…255) shining through it, the way light adds up on film. `eaten` (small, 0…1):
    where the film itself is burnt and holds back the picture, blue first and red last, so the glow keeps its colour on white things too.
    """
    h, w = img.shape[:2]
    base = cv2.convertScaleAbs(img, alpha=gain) if gain > 1.003 else img
    if eaten is not None:
        stays = 255 * (1 - eaten[..., None] * np.float32((0.96, 0.82, 0.3)))
        base = cv2.multiply(base, _large(stays, w, h), scale=1 / 255)
    full = _large(cv2.GaussianBlur(light, (0, 0), 1.1), w, h)
    return _grain(cv2.bitwise_not(cv2.multiply(cv2.bitwise_not(base), cv2.bitwise_not(full), scale=1 / 255)), n, grain)


def _size(img):
    h, w = img.shape[:2]
    return LOW, max(8, round(LOW * h / w))


def _burning(img, amount, t, n, seed, ramp=BURN):
    if amount <= 0.004:
        return img
    lw, lh = _size(img)
    flicker = 1 + 0.07 * math.sin(n * 2.4 + seed) + 0.05 * math.sin(n * 5.1)
    heat = cv2.GaussianBlur(_heat(seed, lw, lh, amount * flicker, t), (0, 0), lw / 90)
    heat = heat * 0.86 + 0.3 * amount * cv2.GaussianBlur(heat, (0, 0), lw / 9)  # light spreads inside the film
    light = ramp[np.clip(heat * 255, 0, 255).astype(np.uint8)]
    # the gate shakes a little while the film burns
    d = amount * img.shape[1] * 0.006
    img = cv2.warpAffine(img, np.float32([[1.012, 0, -0.006 * img.shape[1] + d * math.sin(n * 3.7)], [0, 1.012, -0.006 * img.shape[0] + d * math.cos(n * 4.9)]]), (img.shape[1], img.shape[0]), borderMode=cv2.BORDER_REFLECT_101) if amount > 0.12 else img
    return _lit(img, light, 1 + 0.7 * amount ** 3, n, 10 * amount, np.clip((heat - 0.1) / 0.42, 0, 1))


def _leaking(img, amount, t, n, seed):
    """Light that got into the camera: wide soft veils of orange, pink and a little violet that drift over the picture."""
    if amount <= 0.004:
        return img
    lw, lh = _size(img)
    x, y = _grid(lw, lh)
    side = 1 if seed % 2 else -1
    go = -0.35 + 1.7 * t
    light = np.zeros((lh, lw, 3), np.float32)
    clouds = _scroll(_noise(seed + 3, lw, lh, 2), side * 0.3 * t, 0.2 * t)
    for colour, lean, wide, late, strong in (((255, 92, 14), 0.55, 0.34, 0.0, 1.05), ((255, 34, 84), -0.3, 0.26, 0.18, 0.7), ((255, 196, 104), 0.7, 0.15, 0.04, 0.8), ((120, 60, 255), 0.5, 0.2, 0.32, 0.35)):
        at = (x if side > 0 else 1 - x) + lean * (y - 0.5) - (go - late)
        band = np.exp(-(at / wide) ** 2) * (0.25 + 1.0 * clouds) * strong
        light += band[..., None] * np.float32(colour[::-1])
    held = np.clip(light.max(axis=2) / 255 * amount, 0, 1) * 0.55
    return _lit(img, light * amount * 1.15, 1 + 0.25 * amount, n, 5 * amount, held)


def _glaring(img, amount, t, n, seed):
    """The sun straight into the lens: bright parts of the picture bleed into long streaks, and a hot spot with its ghosts crosses it."""
    if amount <= 0.004:
        return img
    lw, lh = _size(img)
    small = cv2.resize(img, (lw, lh), interpolation=cv2.INTER_AREA).astype(np.float32)
    bright = np.clip(small - (205 - 90 * amount), 0, 255) * (1 + 1.6 * amount)
    bright = 0.35 * bright + 0.65 * bright.max(axis=2, keepdims=True) * np.float32((0.72, 0.9, 1.0))  # strong light loses the colour of things and turns warm
    streak = cv2.GaussianBlur(bright, (0, 0), lw * 0.16, sigmaY=0.7) * 2.6 + cv2.GaussianBlur(bright, (0, 0), lw * 0.05) * 1.2
    x, y = _grid(lw, lh)
    tall = lh / lw
    side = 1 if seed % 2 else -1
    cx, cy = 0.5 + side * (0.95 - 1.9 * t) * 0.62, 0.34 + 0.12 * math.sin(math.pi * t)
    r = np.sqrt((x - cx) ** 2 + ((y - cy) * tall) ** 2)
    core = np.exp(-(r / (0.07 + 0.2 * amount)) ** 1.25) * 1.9 + np.exp(-r / (0.26 + 0.42 * amount)) * (0.3 + 0.95 * amount ** 3)
    line = np.exp(-np.abs((y - cy) * tall) / (0.006 + 0.01 * amount)) * np.exp(-np.abs(x - cx) / 0.75) * 1.1
    rays = np.clip(np.cos(np.arctan2((y - cy) * tall, x - cx) * 7 + seed), 0, 1) ** 14 * np.exp(-r / 0.5) * 0.45
    light = (core + rays)[..., None] * np.float32((196, 232, 255)) + line[..., None] * np.float32((255, 214, 150)) + streak * np.float32((0.86, 0.95, 1.0))
    for far, size, colour in ((0.55, 0.05, (90, 190, 255)), (0.9, 0.09, (120, 110, 255)), (1.35, 0.035, (255, 190, 120)), (1.7, 0.13, (110, 150, 255))):
        gx, gy = cx + (0.5 - cx) * far * 1.6, cy + (0.5 - cy) * far * 1.6
        d = np.sqrt((x - gx) ** 2 + ((y - gy) * tall) ** 2)
        ring = np.clip((size - d) / 0.012, 0, 1) * (0.35 + 0.65 * np.clip(d / size, 0, 1) ** 3)
        light += ring[..., None] * np.float32(colour) * 0.34
    return _lit(img, light * amount, 1 + 0.8 * amount ** 2, n, 4 * amount)


def _warp(img, shift=(0, 0), zoom=1.0, turn=0.0, border=cv2.BORDER_REFLECT_101):
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), turn, zoom)
    m[:, 2] += (shift[0] * w, shift[1] * h)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=border)


def _moved(img, at, before, border=cv2.BORDER_REFLECT_101, most=14):
    """The picture where `at` puts it, blurred along the way from `before`, like a shutter that stays open. Each: (dx, dy, zoom, degrees)."""
    far = max(abs(at[0] - before[0]) * 60, abs(at[1] - before[1]) * 60, abs(at[2] - before[2]) * 40, abs(at[3] - before[3]) * 1.3)
    steps = int(min(most, max(1, round(far))))
    if steps == 1:
        return img if at == (0, 0, 1, 0) else _warp(img, at[:2], at[2], at[3], border)
    whole = img.shape[1::-1]
    if steps > 5:  # what is smeared that much needs no fine detail
        img = cv2.resize(img, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    total = None
    for i in range(steps):
        f = i / (steps - 1) * 0.85  # a shutter is open for most of a frame, not all of it
        p = [a + (b - a) * f for a, b in zip(at, before)]
        part = _warp(img, p[:2], p[2], p[3], border).astype(np.float32)
        total = part if total is None else cv2.add(total, part)
    out = (total / steps).astype(np.uint8)
    return cv2.resize(out, whole, interpolation=cv2.INTER_LINEAR) if steps > 5 else out


def _slid(film, at, before, size, axis):
    """A window of `size` pixels on a long strip of pictures at `at`, smeared evenly along the way it has come since `before`."""
    far = int(abs(at - before) * 0.85)
    a = int(round(min(at, at + (before - at) * 0.85)))
    along = film.shape[axis]
    pick = np.clip(np.arange(a, a + size + far), 0, along - 1)
    part = film[pick] if axis == 0 else film[:, pick]
    if far < 2:
        return part[:size] if axis == 0 else part[:, :size]
    part = cv2.blur(part, (1, far + 1) if axis == 0 else (far + 1, 1), anchor=(0, 0), borderType=cv2.BORDER_REPLICATE)
    return part[:size] if axis == 0 else part[:, :size]


def _glitched(img, amount, n, seed):
    """A broken signal: stripes jump sideways and the colours come apart. It changes in jolts, not on every frame."""
    if amount <= 0.02:
        return img
    h, w = img.shape[:2]
    rng = np.random.default_rng(seed * 1000 + n // 2)
    out = img.copy()
    for _ in range(int(3 + 11 * amount)):
        a = int(rng.integers(0, h))
        b = min(h, a + int(h * rng.uniform(0.008, 0.09)))
        out[a:b] = np.roll(out[a:b], int(w * rng.uniform(-0.22, 0.22) * amount), axis=1)
    s = int(w * 0.028 * amount * rng.uniform(0.5, 1.3)) + 1
    out[:, :, 2] = np.roll(out[:, :, 2], s, axis=1)
    out[:, :, 0] = np.roll(out[:, :, 0], -s, axis=1)
    k = max(2, round(h / 480))
    out[::2 * k] = (out[::2 * k] * (1 - 0.35 * amount)).astype(np.uint8)
    if rng.random() < 0.35 * amount:
        out = cv2.convertScaleAbs(out, alpha=1 + 0.4 * amount, beta=20 * amount)
    return out


def _mix(a, b, f):
    return a if f <= 0 else b if f >= 1 else cv2.addWeighted(a, 1 - f, b, f, 0)


def _roll_at(t):
    """How many pictures the film has run on: it slips, runs through three of them and catches."""
    return 3 * (_smooth(t * 1.02) * 0.65 + 0.35 * _smooth((t - 0.12) / 0.8))


def _rolled(a, b, t, was, n):
    h, w = a.shape[:2]
    gap = round(h * 0.045)
    strip = np.full((gap, w, 3), 9, np.uint8)  # the bar between two pictures, with the holes of the film
    hole, wide = round(w * 0.034), round(w * 0.05)
    for x in range(round(wide * 0.5), w, wide * 2):
        cv2.rectangle(strip, (x, gap // 2 - hole // 3), (x + hole, gap // 2 + hole // 3), (196, 214, 226), -1, cv2.LINE_AA)
    film = np.concatenate([a, strip, a, strip, b, strip, b])
    out = _slid(film, _roll_at(t) * (h + gap), _roll_at(was) * (h + gap), h, 0)
    warm = _hill(t) * 0.5
    return _leaking(np.ascontiguousarray(out), warm * 0.8, t, n, 5)


def join(kind, a, b, i, frames, seed=1):
    """Frame `i` of a transition of `frames` frames from picture `a` to picture `b`."""
    t, was = (i + 1) / (frames + 1), max(0.0, i / (frames + 1))
    if kind in ("burn", "gold"):  # the change itself happens where everything is burnt white
        amount = _hill(t, 0.68)
        return _burning(_mix(a, b, _smooth((t - 0.44) / 0.12)), amount, t, i, seed, GOLD if kind == "gold" else BURN)
    if kind == "leak":
        return _leaking(_mix(a, b, _smooth((t - 0.3) / 0.4)), _hill(t, 1.6), t, i, seed)
    if kind == "glare":
        return _glaring(_mix(a, b, _smooth((t - 0.42) / 0.16)), _hill(t, 0.55), t, i, seed)
    if kind == "roll":
        return _rolled(a, b, t, was, i)
    if kind == "whip":
        def at(x):  # both pictures hang side by side and the camera is thrown over: slow, very fast, slow
            return 0.5 * (2 * x) ** 4 if x < 0.5 else 1 - 0.5 * (2 - 2 * x) ** 4
        w, right = a.shape[1], seed % 2 == 1
        film = np.concatenate([a, b] if right else [b, a], axis=1)
        place = [at(v) * w if right else (1 - at(v)) * w for v in (t, was)]
        return np.ascontiguousarray(_slid(film, *place, w, 1))
    if kind == "spin":
        def at(x):
            return 0.5 * (2 * x) ** 3 if x < 0.5 else 1 - 0.5 * (2 - 2 * x) ** 3
        p, q = at(t), at(was)
        if t < 0.5:
            return _moved(a, (0, 0, 1 + 1.1 * p, -180 * p), (0, 0, 1 + 1.1 * q, -180 * q), most=18)
        return _moved(b, (0, 0, 1 + 1.1 * (1 - p), 180 * (1 - p)), (0, 0, 1 + 1.1 * (1 - q), 180 * (1 - q)), most=18)
    if kind == "glitch":
        rng = np.random.default_rng(seed * 77 + i // 2)
        return _glitched(b if t > 0.5 or (t > 0.25 and rng.random() < t * 0.7) else a, _hill(t), i, seed)
    raise ValueError(f"Unknown transition: {kind}")


def move(kind, img, i, frames, out=False, seed=2):
    """Frame `i` of a clip that comes in (or goes out) during `frames` frames."""
    j = frames - 1 - i if out else i
    x, x0 = (j + 0.5) / frames, max(0.0, (j - 0.5 if not out else j + 1.5) / frames)
    ease = lambda v: (1 - min(1.0, max(0.0, v))) ** 3  # noqa: E731  quick at first, then it settles
    k, k0 = ease(x), ease(x0)
    if kind == "fade":
        return cv2.convertScaleAbs(img, alpha=_smooth(x))
    if kind == "flash":
        return _lit(img, np.full((*_size(img)[::-1], 3), 255 * (1 - x) ** 2, np.float32), 1 + (1 - x), i)
    if kind in ("burn", "gold", "leak", "glare"):  # out of the dark into the light, and from there into the picture
        dark = _smooth(x / 0.22)
        img = img if dark >= 1 else cv2.convertScaleAbs(img, alpha=dark)
        amount = min(1.0, (1 - x) ** 0.75 * 1.05) * (0.25 + 0.75 * _smooth(x / 0.3))
        t = (0.5 + 0.5 * x) if not out else 0.5 - 0.5 * x
        if kind == "leak":
            return _leaking(img, amount, t, i, seed)
        if kind == "glare":
            return _glaring(img, amount, t, i, seed)
        return _burning(img, amount, t, i, seed, GOLD if kind == "gold" else BURN)
    if kind == "blur":
        s = k * img.shape[1] * 0.05
        return img if s < 0.6 else cv2.resize(cv2.GaussianBlur(cv2.resize(img, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA), (0, 0), max(0.3, s / 4)), img.shape[1::-1], interpolation=cv2.INTER_CUBIC) if s > 6 else cv2.GaussianBlur(img, (0, 0), s)
    if kind == "glitch":
        return _glitched(img, 1 - x, i, seed)
    if kind == "shake":
        d = (1 - x) ** 1.5
        p, q = ((0.045 * d * math.sin(v * 9.7), 0.03 * d * math.cos(v * 12.1), 1 + 0.14 * d, 2.6 * d * math.sin(v * 7.3)) for v in (i * 0.55, (i - 1) * 0.55))
        return _moved(img, p, q)
    if kind in ("left", "right", "up", "down"):  # over black, from (or to) that side
        axis = 1 if kind in ("left", "right") else 0
        size = img.shape[axis]
        first = kind in ("left", "up")
        film = np.concatenate([img, np.zeros_like(img)] if first else [np.zeros_like(img), img], axis=axis)
        return np.ascontiguousarray(_slid(film, *(v * size if first else (1 - v) * size for v in (k, k0)), size, axis))
    here = {"zoomin": lambda v: (0, 0, 1 - 0.55 * v, 0), "zoomout": lambda v: (0, 0, 1 + 0.9 * v, 0), "spin": lambda v: (0, 0, 1 - 0.75 * v, -200 * v)}[kind]
    return cv2.convertScaleAbs(_moved(img, here(k), here(k0), cv2.BORDER_CONSTANT), alpha=_smooth(x / 0.35))
