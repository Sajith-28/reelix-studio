"""
REELIX — what this machine can take.

On a PC the video work uses every core and the best settings. A free cloud server (Render: 512 MB of memory, a tenth of
a core) is stopped as soon as it runs out of memory, so there the edit is made at 720p with one thread. Render sets
RENDER by itself; REELIX_SMALL=1 or 0 decides by hand.
"""

import os
import shutil

from services.audio import get_ffmpeg_bin

_said = os.getenv("REELIX_SMALL", "").strip()
SMALL = _said == "1" if _said else bool(os.getenv("RENDER"))
MAX_LONG_SIDE = 1280 if SMALL else 1920  # Instagram delivers 1080x1920; larger footage only slows the edit down
JOBS = 1 if SMALL else 2  # ffmpeg and onnxruntime already use every core

if SMALL:
    os.environ.setdefault("OPENCV_FFMPEG_THREADS", "1")


def ffmpeg() -> list:
    """Start of an ffmpeg command. On a small server the web page must still be answered while a video is made."""
    if not SMALL:
        return [get_ffmpeg_bin()]
    return [*(["nice", "-n", "15"] if shutil.which("nice") and os.name == "posix" else []), get_ffmpeg_bin(), "-filter_threads", "1", "-filter_complex_threads", "1"]


def reading() -> list:
    """Goes right before `-i` of the video."""
    return ["-threads", "1"] if SMALL else []


def h264(preset, crf) -> list:
    if not SMALL:
        return ["-c:v", "libx264", "-preset", preset, "-crf", str(crf)]
    return ["-c:v", "libx264", "-preset", "ultrafast", "-crf", str(max(int(crf), 21)), "-threads", "1"]


def need_power(what):
    if SMALL:
        raise ValueError(f"{what} needs more memory than the free online server has. Open the project on your computer with START-LOCAL.bat for this.")
