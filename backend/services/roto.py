"""
REELIX — roto text (captions behind the person)

Robust Video Matting (MobileNetV3, ONNX, CPU) cuts the person out per frame. Only the ranges that
carry a "behind" caption are processed. The result is a small grayscale matte video, used by both
the live preview (canvas) and the export (ffmpeg maskedmerge), so both show the same edge.

Model: github.com/PeterL1n/RobustVideoMatting (GPL-3.0), 15 MB, downloaded once on first use.
"""

import hashlib
import os
import subprocess

from services import host
from services.audio import get_ffmpeg_bin, get_video_info

MODEL_URL = "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx"
MODEL_SHA256 = "88d4531297118f595bf2fd60f6f566aec2e559393802d1f436c380f0cbbd2828"
MODEL_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models", "rvm_mobilenetv3_fp32.onnx"))
MATTE_LONG_SIDE = 768
WARMUP_SECONDS = 0.4  # the network is recurrent: let it settle before the caption appears

# Style of a caption placed behind the person; users override it with rotoFont / rotoScale / rotoX / rotoY / rotoWords.
# Keep in step with heroStyle() in frontend/src/lib/roto.js.
def hero_style(style: dict) -> dict:
    scale = float(style.get("rotoScale") or 2.4)
    return {**style, "renderer": "dom", "mixBlendMode": "normal", "templateId": None,
            "fontFamily": style.get("rotoFont") or "Anton", "fontWeight": 900, "accentFontFamily": None, "captionLayout": None, "kinetic": False,
            "fontSize": round(30 * scale), "color": style.get("rotoColor") or "#ffffff",
            "xPercent": style.get("rotoX") if style.get("rotoX") is not None else 50,
            "yPercent": style.get("rotoY") if style.get("rotoY") is not None else 30,
            "maxWordsPerLine": style.get("rotoWords") or 2, "textTransform": "uppercase", "letterSpacing": 0,
            "lineHeight": 1.05, "highlightMode": "none", "karaoke": False, "activeScale": 1, "italic": False, "flipH": False,
            "backgroundColor": "transparent", "borderStyle": 1, "bgPadding": 0, "strokeWidth": 0, "textAlign": "center",
            "shadowType": "cinematic", "shadowBlur": 16, "shadowOpacity": 0.35, "shadowDistance": 3, "shadowColor": "#000000",
            "maxWidth": 0.96, "transition": "Fade In + Slide Up"}


def ensure_model():
    if os.path.exists(MODEL_PATH):
        return MODEL_PATH
    import httpx
    os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
    try:
        res = httpx.get(MODEL_URL, follow_redirects=True, timeout=120.0)
        res.raise_for_status()
    except httpx.HTTPError as e:
        raise RuntimeError(f"Could not download the roto model (15 MB, needed once): {e}") from e
    if hashlib.sha256(res.content).hexdigest() != MODEL_SHA256:
        raise RuntimeError("The downloaded roto model failed its checksum; nothing was installed.")
    with open(MODEL_PATH + ".part", "wb") as f:
        f.write(res.content)
    os.replace(MODEL_PATH + ".part", MODEL_PATH)
    return MODEL_PATH


def behind_ranges(captions, fps, total_frames):
    """Merged [first, last) frame ranges of the captions flagged `behind`, with warm-up."""
    spans = sorted((max(0, int((c["start"] - WARMUP_SECONDS) * fps)), min(total_frames, int(c["end"] * fps) + 2))
                   for c in captions if c.get("behind"))
    out = []
    for a, b in spans:
        if out and a <= out[-1][1] + int(fps * 0.5):
            out[-1][1] = max(out[-1][1], b)
        elif b > a:
            out.append([a, b])
    return [tuple(r) for r in out]


def matte_for(video_path, captions, out_dir, progress=None) -> dict:
    """
    Builds (or reuses) the matte for the current `behind` captions.
    Returns {"path", "suggest_y"}; suggest_y puts the text just behind the top of the head.
    """
    host.need_power("Cutting out the person")
    import cv2
    import json
    import numpy as np
    import onnxruntime as ort

    info = get_video_info(video_path)
    fps, total = info["fps"], max(1, round(info["duration"] * info["fps"]))
    ranges = behind_ranges(captions, fps, total)
    if not ranges:
        raise ValueError("Mark at least one caption as “Behind” first.")
    tag = hashlib.sha1(f"{os.path.basename(video_path)}{ranges}".encode()).hexdigest()[:12]
    stem = os.path.splitext(os.path.basename(video_path))[0]
    out_path, meta_path = (os.path.join(out_dir, f"{stem}_matte_{tag}{ext}") for ext in (".mp4", ".json"))
    if os.path.exists(out_path) and os.path.exists(meta_path):
        with open(meta_path) as f:
            return {"path": out_path, **json.load(f)}

    ensure_model()
    k = min(1.0, MATTE_LONG_SIDE / max(info["width"], info["height"]))
    w, h = (max(2, round(v * k / 2) * 2) for v in (info["width"], info["height"]))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = max(1, (os.cpu_count() or 4) * 2 // 3)
    net = ort.InferenceSession(MODEL_PATH, opts, providers=["CPUExecutionProvider"])
    ratio = np.array([min(1.0, 384 / max(w, h))], np.float32)

    read = subprocess.Popen([get_ffmpeg_bin(), "-v", "error", "-i", video_path, "-vf", f"scale={w}:{h}:flags=area",
                             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    part = out_path + ".part.mp4"
    write = subprocess.Popen([get_ffmpeg_bin(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}",
                              "-r", str(fps), "-i", "-", "-vf", "scale=in_range=full:out_range=limited,format=yuv420p",
                              "-color_range", "tv", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-g", "15",
                              "-movflags", "+faststart", part], stdin=subprocess.PIPE)
    todo, done, tops = sum(b - a for a, b in ranges), 0, []
    black = bytes(w * h)
    zero = [np.zeros([1, 1, 1, 1], np.float32)] * 4
    state, n, r = zero, 0, 0
    try:
        while True:
            raw = read.stdout.read(w * h * 3)
            if len(raw) < w * h * 3:
                break
            while r < len(ranges) and n >= ranges[r][1]:
                r, state = r + 1, zero
            if r == len(ranges):  # nobody is needed any more: the rest of the video does not have to be read
                for _ in range(max(1, total - n)):
                    write.stdin.write(black)
                break
            if r < len(ranges) and n >= ranges[r][0]:
                src = np.frombuffer(raw, np.uint8).reshape(h, w, 3).transpose(2, 0, 1)[None].astype(np.float32) / 255
                _, pha, *state = net.run(None, {"src": src, "r1i": state[0], "r2i": state[1], "r3i": state[2],
                                                "r4i": state[3], "downsample_ratio": ratio})
                # Tighten the edge a little: a half-transparent halo is what makes automatic roto look cheap.
                a = np.clip((pha[0, 0] - 0.08) / 0.84, 0, 1)
                write.stdin.write((a * 255 + 0.5).astype(np.uint8).tobytes())
                if done % 5 == 0:
                    rows = np.flatnonzero((a > 0.5).sum(axis=1) > w * 0.06)
                    if len(rows):
                        tops.append(rows[0] / h * 100)
                done += 1
                if progress and done % 5 == 0:
                    progress(done / todo)
            else:
                write.stdin.write(black)
            n += 1
    finally:
        read.stdout.close()
        read.kill()
        write.stdin.close()
        code = write.wait()
    if code != 0 or not n:
        raise RuntimeError("Could not write the roto matte.")
    os.replace(part, out_path)
    top = float(np.median(tops)) if tops else None
    meta = {"suggest_y": None if top is None else round(min(60.0, max(14.0, top + 3.0)), 1), "person_found": bool(tops)}
    with open(meta_path, "w") as f:
        json.dump(meta, f)
    return {"path": out_path, **meta}


def put_person_in_front(captioned, clean, matte, out_path):
    """captioned where the matte is black, the untouched footage where the person is."""
    graph = ("[0:v]format=gbrp[t];[1:v]format=gbrp[c];"
             "[2:v][1:v]scale2ref=flags=bicubic[m0][ref];[ref]nullsink;"
             "[m0]scale=in_range=limited:out_range=full,format=gray,format=gbrp[m];"
             "[t][c][m]maskedmerge,format=yuv420p[v]")
    p = subprocess.run([get_ffmpeg_bin(), "-y", "-v", "error", "-i", captioned, "-i", clean, "-i", matte,
                        "-filter_complex", graph, "-map", "[v]", "-map", "1:a?", "-c:a", "copy",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", out_path], capture_output=True)
    if p.returncode != 0:
        raise RuntimeError(f"Roto compositing failed: {p.stderr.decode('utf-8', 'ignore')[-500:]}")
    return out_path
