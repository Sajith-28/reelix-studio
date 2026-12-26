"""
REELIX — roto text (captions behind the person)

MediaPipe's selfie segmenter finds the person in every frame. The captioned
video and the clean video are then blended with that matte, so *any* caption
style — LibASS, difference, Negative Nano — can sit behind the speaker.
The browser preview runs the same model file (components/RotoCanvas.jsx).
"""

import os
import subprocess

from services.audio import get_ffmpeg_bin
from services.jobs import UserError

MODEL = os.path.join(os.path.dirname(__file__), "..", "models", "selfie_segmenter.tflite")
WORK_SIDE = 512  # the matte is refined at this size, then scaled to the frame


def roto_style(style: dict) -> dict:
    """The style behind-the-person captions use. Mirrors rotoStyle() in lib/roughCut.js."""
    return {**style, "yPercent": style.get("rotoYPercent", 30), "position": "custom",
            "fontSize": round(float(style.get("fontSize", 32)) * float(style.get("rotoScale", 1.5))),
            "maxWordsPerLine": style.get("rotoWordsPerLine", 2)}


def split_roto(captions: list, style: dict) -> tuple:
    """(captions behind the person, captions in front)."""
    mode = style.get("rotoMode", "off")
    if mode == "all":
        return list(captions), []
    if mode == "picked":
        return [c for c in captions if c.get("roto")], [c for c in captions if not c.get("roto")]
    return [], list(captions)


def refine(mask, guide, radius=8, eps=1e-3):
    """Guided filter: pulls the soft 256 px mask onto the real hair and shoulder edges."""
    import cv2
    box = lambda x: cv2.boxFilter(x, -1, (2 * radius + 1, 2 * radius + 1))  # noqa: E731
    mg, mm = box(guide), box(mask)
    a = (box(guide * mask) - mg * mm) / (box(guide * guide) - mg * mg + eps)
    b = mm - a * mg
    return box(a), box(b)


class PersonMatte:
    def __init__(self):
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions, vision
        except ImportError as exc:
            raise UserError("Roto text needs MediaPipe on the backend. Run: pip install -r backend/requirements.txt") from exc
        self.mp = mp
        with open(MODEL, "rb") as fh:  # a buffer, because MediaPipe mishandles some Windows paths
            model = fh.read()
        options = vision.ImageSegmenterOptions(
            base_options=BaseOptions(model_asset_buffer=model),
            running_mode=vision.RunningMode.VIDEO, output_confidence_masks=True, output_category_mask=False)
        try:
            self.segmenter = vision.ImageSegmenter.create_from_options(options)
        except OSError as exc:  # Linux without the GL runtime libraries
            raise UserError(f"Roto text could not start MediaPipe ({exc}). On Linux install: libegl1 libgles2 libgl1") from exc
        self.previous = None

    def __call__(self, frame, ms: int):
        """Person coverage 0…1 (float32, frame size) for a BGR frame."""
        import cv2
        import numpy as np
        h, w = frame.shape[:2]
        k = min(1.0, WORK_SIDE / max(h, w))
        small = cv2.resize(frame, (max(2, round(w * k)), max(2, round(h * k))), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        result = self.segmenter.segment_for_video(self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb), ms)
        mask = np.squeeze(result.confidence_masks[-1].numpy_view()).astype(np.float32)
        if mask.shape != small.shape[:2]:
            mask = cv2.resize(mask, (small.shape[1], small.shape[0]))
        # Steady the edge between frames, but follow real movement at once.
        if self.previous is not None and self.previous.shape == mask.shape:
            change = np.abs(mask - self.previous)
            mask = self.previous + (mask - self.previous) * np.clip(0.45 + change * 2, 0, 1)
        self.previous = mask

        guide = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
        a, b = refine(mask, guide)
        full = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
        matte = cv2.resize(a, (w, h)) * full + cv2.resize(b, (w, h))
        return np.clip((matte - 0.25) / 0.5, 0, 1)

    def close(self):
        self.segmenter.close()


def person_over(clean, captioned, matte):
    """Puts the person from `clean` back on top of `captioned`."""
    import cv2
    return cv2.blendLinear(clean, captioned, matte, 1.0 - matte)


def composite_behind_person(clean_path, captioned_path, captions, info, output_path, progress=lambda p: None):
    """Writes `captioned_path` with the person from `clean_path` in front of the text."""
    import cv2
    matte = PersonMatte()
    a, b = cv2.VideoCapture(clean_path), cv2.VideoCapture(captioned_path)
    w, h, fps = int(b.get(cv2.CAP_PROP_FRAME_WIDTH)), int(b.get(cv2.CAP_PROP_FRAME_HEIGHT)), info["fps"]
    spans = [(int(c["start"] * fps) - 1, int(c["end"] * fps) + 2) for c in captions]
    total = max(1, int(info["duration"] * fps))
    proc = subprocess.Popen(
        [get_ffmpeg_bin(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
         "-i", clean_path, "-map", "0:v:0", "-map", "1:a:0?", "-c:v", "libx264", "-preset", "fast", "-crf", "17",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", output_path],
        stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n = 0
    try:
        while True:
            ok_a, clean = a.read()
            ok_b, frame = b.read()
            if not (ok_a and ok_b):
                break
            if any(s <= n < e for s, e in spans):
                frame = person_over(clean, frame, matte(clean, int(n * 1000 / fps)))
            else:
                matte.previous = None
            proc.stdin.write(frame.tobytes())
            n += 1
            if n % 15 == 0:
                progress(min(1.0, n / total))
    finally:
        a.release()
        b.release()
        matte.close()
        proc.stdin.close()
        code = proc.wait()
    if code or not n:
        raise RuntimeError("FFmpeg failed while compositing the roto text")
    return output_path
