"""
REELIX — the camera of a client edit: automatic zooms that keep the people in the picture, and the editor's own framing.

Mirrored in frontend/src/lib/camera.js, which moves the preview without asking the server: change both together.
A key is [time, zoom, x, y, moment]; x and y say which part of the picture the zoom goes to (0 = left / top, 1 = right / bottom).
"""

import json
import os
import subprocess
import threading

from services.audio import get_ffmpeg_bin, get_video_info

EDGE = 0.06  # room between a head and the edge of the picture
EVERY = 1.0  # seconds between two looks
LOOK = 384   # longest side the pictures are looked at


_looking = threading.Lock()  # the editor asks for the titles while the video is still being prepared: one search is enough


def people(video, report=lambda f: None):
    with _looking:
        return _people(video, report)


def _people(video, report):
    """[[second, left, right, top]] of everybody's heads, as shares of the picture. Found once per cut."""
    path = os.path.splitext(video)[0] + ".where"
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        pass
    import numpy as np
    import onnxruntime as ort

    from services import roto
    roto.ensure_model()
    info = get_video_info(video)
    k = LOOK / max(info["width"], info["height"])
    w, h = (max(32, round(info[s] * k / 32) * 32) for s in ("width", "height"))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = max(1, (os.cpu_count() or 4) * 2 // 3)
    net = ort.InferenceSession(roto.MODEL_PATH, opts, providers=["CPUExecutionProvider"])
    read = subprocess.Popen([get_ffmpeg_bin(), "-v", "error", "-i", video, "-vf", f"fps={1 / EVERY},scale={w}:{h}:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    zero, out, n, total = [np.zeros([1, 1, 1, 1], np.float32)] * 4, [], 0, max(1, info["duration"] / EVERY)
    try:
        while len(raw := read.stdout.read(w * h * 3)) == w * h * 3:
            src = np.frombuffer(raw, np.uint8).reshape(h, w, 3).transpose(2, 0, 1)[None].astype(np.float32) / 255
            state = zero
            for _ in range(2):  # a second look at the same picture is much surer
                _, pha, *state = net.run(None, {"src": src, "r1i": state[0], "r2i": state[1], "r3i": state[2], "r4i": state[3], "downsample_ratio": np.array([1.0], np.float32)})
            who = pha[0, 0] > 0.5
            rows = np.flatnonzero(who.sum(axis=1) > w * 0.04)
            if len(rows) > h * 0.08:
                top = rows[0]
                band = who[top: top + max(4, int((rows[-1] - top) * 0.18))]
                cols = np.flatnonzero(band.sum(axis=0) > band.shape[0] * 0.06)
                if len(cols):
                    out.append([round(n * EVERY, 2), round(float(cols[0]) / w, 3), round(float(cols[-1] + 1) / w, 3), round(float(top) / h, 3)])
            n += 1
            report(min(1.0, n / total))
    finally:
        read.stdout.close()
        read.kill()
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(out, f)
    os.replace(path + ".tmp", path)
    return out


# ───────────────────────────── automatic zooms ─────────────────────────────

BASE, TALK, OPEN, CLOSE, CARD, FOLLOW = 1.0, 1.135, 1.14, 1.22, 1.45, 1.17


def plan(elements, seconds, front, who=(), to_source=lambda t: t):
    """
    (keys, moments): settle in, still under titles, ease in while only talking. `front` are the elements that need a still picture.
    A moment is one zoom from its start to its end, with the heads that have to stay in view; the editor can change each of them.
    """
    keys, kinds = [[0.0, OPEN, 0.5, 0.5, 0], [0.95, BASE, 0.5, 0.5, 0]], ["open"]

    def new(kind):
        kinds.append(kind)
        return len(kinds) - 1
    after = 1.0  # nothing before the opening move has finished
    full = [e for e in elements if e["type"] == "media" and e["layout"] == "full"]
    late = max((e["end"] for e in full), default=None)
    marks = sorted((e["start"], e["end"]) for e in front) + [(seconds, seconds)]
    flip = 0
    for a, b in marks:
        if a - after >= 2.0 and (late is None or after < late - 0.1):
            stop = min(a, full[0]["start"]) if full and full[0]["start"] > after else a
            if stop - after >= 1.6:
                y, m = (0.0, 0.5)[flip % 2], new("talk")
                flip += 1
                keys += [[after + 0.1, BASE, 0.5, y, m], [after + 0.75, TALK, 0.5, y, m], [stop - 0.4, TALK, 0.5, y, m], [stop - 0.02, BASE, 0.5, y, m]]
        after = max(after, b)
    closing = None
    if late is not None:
        closing = new("close")
        keys = [k for k in keys if k[0] < late] + [[late, CLOSE + 0.16, 0.5, 0.25, closing], [late + 1.4, CLOSE, 0.5, 0.25, closing]]
    for e in elements:
        if e["type"] == "media" and e["layout"] == "card" and not e.get("behind"):
            m, far = new("card"), late is not None and e["start"] > late
            rest = [CLOSE, 0.5, 0.25, closing] if far else [BASE, 0.5, 0.2, m]
            keys = [k for k in keys if not e["start"] - 0.5 < k[0] < e["end"] + 0.5]
            keys += [[e["start"] - 0.45, *rest], [e["start"] + 0.2, CARD, 0.5, 0.2, m], [e["end"], CARD, 0.5, 0.2, m], [e["end"] + 0.6, *rest]]
        if e["type"] == "follow" and late is None:
            m = new("follow")
            keys = [k for k in keys if k[0] < e["start"] - 0.05]
            keys += [[e["start"] - 0.03, BASE, 0.5, 0.5, m], [e["start"], FOLLOW, 0.5, 0.5, m], [e["end"], BASE, 0.5, 0.5, m]]
    keys = sorted(([round(k[0], 4), *k[1:]] for k in keys), key=lambda k: k[0])
    moments = []
    for m, kind in enumerate(kinds):
        own = [k for k in keys if k[4] == m]
        top = max(own, key=lambda k: k[1], default=None)
        if top is None or top[1] <= 1.001:
            moments.append(None)
            continue
        a, b = own[0][0], own[-1][0] if kind != "close" else seconds
        near = [p for p in who if a - EVERY <= p[0] <= b + EVERY]
        moments.append({"kind": kind, "start": round(max(0.0, a), 2), "end": round(b, 2), "at": round(to_source(max(0.0, top[0])), 2), "z": top[1], "x": top[2], "y": top[3],
                        "box": [min(p[1] for p in near), max(p[2] for p in near), min(p[3] for p in near)] if near else None})
    return keys, moments


def aim(z, x, y, box):
    """The zoom nearest to the wished one that keeps every head in the picture."""
    if not box or z <= 1.001:
        return z, x, y
    left, right, top = box
    z = min(z, max(1.0, 1 / min(1.0, right - left + 2 * EDGE)))
    if z <= 1.004:
        return 1.0, 0.5, 0.5
    free = 1 - 1 / z  # how far the view can travel
    lo, hi = right + EDGE - 1 / z, left - EDGE
    at = min(max(x * free, min(lo, hi)), max(lo, hi)) if lo <= hi else (lo + hi) / 2
    x = min(1.0, max(0.0, at / free))
    y = min(1.0, max(0.0, min(y * free, max(0.0, top - EDGE)) / free))
    return z, x, y


def number(value, usual, low, high):
    try:
        return min(high, max(low, float(value)))
    except (TypeError, ValueError):
        return usual


def own_of(moment, options):
    """What the editor changed about this zoom, or {}."""
    return next((o for o in (options.get("zooms") or []) if isinstance(o, dict) and abs(float(o.get("at", -99)) - moment["at"]) < 0.6), {})


def settled(moment, options):
    """(zoom, x, y) of a moment after the editor's wishes."""
    own = own_of(moment, options)
    if own.get("off"):
        return 1.0, 0.5, 0.5
    z, x, y = 1 + (moment["z"] - 1) * number(options.get("zoom_amount"), 1.0, 0.0, 3.0), moment["x"], moment["y"]
    if options.get("keep_people") is not False:
        z, x, y = aim(z, x, y, moment["box"])
    return number(own.get("z"), z, 1.0, 3.0), number(own.get("x"), x, 0.0, 1.0), number(own.get("y"), y, 0.0, 1.0)


def view(keys, moments, options, t):
    """(zoom, left, top) at a time: the picture is drawn `zoom` times as large with its corner at (left, top), in shares of the frame."""
    z, ox, oy = 1.0, 0.0, 0.0
    if options.get("zoom") is not False and keys:
        def at(k):
            m = moments[k[4]]
            if not m:
                return 1.0, 0.0, 0.0
            top, x, y = settled(m, options)
            zoom = 1 + (k[1] - 1) * (top - 1) / (m["z"] - 1)
            return zoom, (1 - zoom) * x, (1 - zoom) * y
        after = next((i for i, k in enumerate(keys) if t < k[0]), len(keys))
        if after == 0 or after == len(keys):
            z, ox, oy = at(keys[0] if after == 0 else keys[-1])
        else:
            a, b = keys[after - 1], keys[after]
            f = min(1.0, max(0.0, (t - a[0]) / max(1e-6, b[0] - a[0])))
            f = f * f * (3 - 2 * f)
            z, ox, oy = (u + (v - u) * f for u, v in zip(at(a), at(b)))
    base = options.get("frame") or {}
    zb = number(base.get("z"), 1.0, 1.0, 3.0)
    if zb > 1:
        ox, oy, z = z * (1 - zb) * number(base.get("x"), 0.5, 0.0, 1.0) + ox, z * (1 - zb) * number(base.get("y"), 0.5, 0.0, 1.0) + oy, z * zb
    return z, ox, oy
