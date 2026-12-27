"""Draws the small moving pictures of every transition and animation into frontend/public/effects: python tools/effect_previews.py [names]"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from services import effects, reel  # noqa: E402
from services.audio import get_ffmpeg_bin  # noqa: E402

W, H, N, BIG = 120, 144, 20, 3
OUT = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "public", "effects")


def scene(top, low, sun, hills, seed, towers=False):
    w, h = W * BIG, H * BIG
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    img = (np.float32(top[::-1]) * (1 - y) + np.float32(low[::-1]) * y) * np.ones((1, w, 1), np.float32)
    glow = np.exp(-np.hypot(np.arange(w) - w * sun[0], (np.arange(h) - h * sun[1])[:, None]) / (w * 0.2))[..., None]
    img = np.clip(img + glow * np.float32(sun[2][::-1]) * 0.8, 0, 255).astype(np.uint8)
    cv2.circle(img, (int(w * sun[0]), int(h * sun[1])), int(w * 0.11), sun[2][::-1], -1, cv2.LINE_AA)
    rng = np.random.default_rng(seed)
    for n, colour in enumerate(hills):
        base = h * (0.6 + 0.14 * n)
        if towers:
            x = 0
            while x < w:
                wide, tall = int(rng.integers(w // 12, w // 6)), int(rng.integers(h // 14, h // 4))
                cv2.rectangle(img, (x, int(base - tall)), (x + wide, h), colour[::-1], -1)
                for a in range(x + 6, x + wide - 6, 12):
                    for b in range(int(base - tall) + 8, h, 16):
                        if rng.random() < 0.3:
                            cv2.rectangle(img, (a, b), (a + 4, b + 6), (140, 214, 255), -1)
                x += wide + 2
        else:
            x = np.arange(w)
            line = base - h * 0.07 * np.sin(x / w * (5 + 3 * n) + rng.random() * 6) - h * 0.03 * np.sin(x / w * 17 + n)
            cv2.fillPoly(img, [np.int32(np.concatenate([np.stack([x, line], 1), [[w, h], [0, h]]]))], colour[::-1], cv2.LINE_AA)
    return img


A = scene((52, 20, 96), (255, 128, 84), (0.62, 0.36, (255, 226, 150)), [(150, 52, 110), (92, 26, 88), (40, 12, 52)], 3)
B = scene((8, 40, 84), (46, 200, 196), (0.32, 0.22, (240, 250, 255)), [(14, 92, 118), (8, 54, 82), (5, 24, 44)], 8, True)


def ffmpeg_join(kind):
    """The ones FFmpeg makes, from the same two pictures."""
    p = {"fps": [20, 1]}
    size = A.shape[1::-1]
    graph = ";".join(f"[{n}:v]trim=end_frame={N // 2}{reel._slow(p, kind, N, n, size)},format=yuv420p,settb=1/20[{x}]" for n, x in enumerate("xy")) + f";[x][y]{reel._blend(p, kind, N)}[v]"
    raw = ["-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{size[0]}x{size[1]}", "-r", "20", "-i"]
    names = []
    for n, img in enumerate((A, B)):
        names.append(os.path.join(OUT, f"_{n}.raw"))
        with open(names[-1], "wb") as f:
            f.write(img.tobytes() * N)
    out = subprocess.run([get_ffmpeg_bin(), "-v", "error", *raw, names[0], *raw, names[1], "-filter_complex", graph, "-map", "[v]", "-frames:v", str(N), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True, check=True).stdout
    for f in names:
        os.remove(f)
    return list(np.frombuffer(out, np.uint8).reshape(-1, *A.shape))


ONLY = sys.argv[1:]


def write(name, frames, before, after):
    if ONLY and name not in ONLY:
        return
    frames = frames()
    pictures = [Image.fromarray(cv2.cvtColor(cv2.resize(f, (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)) for f in (before, *frames, after)]
    pictures[0].save(os.path.join(OUT, f"{name}.webp"), save_all=True, append_images=pictures[1:], duration=[450, *[45] * len(frames), 700], loop=0, quality=58, method=4)


os.makedirs(OUT, exist_ok=True)
for kind in effects.JOINS:
    write(f"join-{kind}", lambda: [effects.join(kind, A, B, i, N) for i in range(N)], A, B)
for kind in reel.KINDS:
    write(f"join-{kind}", lambda: ffmpeg_join(kind), A, B)
write("join-none", lambda: [B], A, B)
dark = np.zeros_like(A)
for kind in effects.MOVES:
    write(f"in-{kind}", lambda: [effects.move(kind, A, i, N) for i in range(N)], dark if kind != "shake" else A, A)
    write(f"out-{kind}", lambda: [effects.move(kind, A, i, N, out=True) for i in range(N)], A, dark if kind != "shake" else A)
write("in-none", lambda: [A], A, A)
write("out-none", lambda: [A], A, A)
print(len(os.listdir(OUT)), "pictures,", round(sum(os.path.getsize(os.path.join(OUT, f)) for f in os.listdir(OUT)) / 1024), "KB")
