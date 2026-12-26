"""
SUBLYX — Audio & Video Processing Service
Handles audio extraction and video metadata inspection using FFmpeg / FFprobe.
"""

import json
import os
import shutil
import subprocess
import tempfile


def get_ffmpeg_bin() -> str:
    """Finds the available ffmpeg binary."""
    # 1. System PATH
    found = shutil.which("ffmpeg")
    if found:
        return found
    # 2. Virtualenv or local paths
    venv_ffmpeg = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "venv", "bin", "ffmpeg"))
    if os.path.exists(venv_ffmpeg):
        return venv_ffmpeg
    node_ffmpeg = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "node_modules", "@ffmpeg-installer", "darwin-arm64", "ffmpeg"))
    if os.path.exists(node_ffmpeg):
        return node_ffmpeg
    return "ffmpeg"


def get_ffprobe_bin() -> str:
    """Finds the available ffprobe binary."""
    # 1. System PATH
    found = shutil.which("ffprobe")
    if found:
        return found
    # 2. Virtualenv or local paths
    venv_ffprobe = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "venv", "bin", "ffprobe"))
    if os.path.exists(venv_ffprobe):
        return venv_ffprobe
    node_ffprobe = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "node_modules", "@ffprobe-installer", "darwin-arm64", "ffprobe"))
    if os.path.exists(node_ffprobe):
        return node_ffprobe
    return "ffprobe"


def extract_audio(video_path: str, output_wav_path: str = None) -> str:
    """
    Extracts 16kHz mono PCM WAV audio from input video file for Whisper processing.
    """
    if not output_wav_path:
        base = os.path.splitext(video_path)[0]
        output_wav_path = f"{base}_audio.wav"

    cmd = [
        get_ffmpeg_bin(),
        "-y",
        "-i", video_path,
        "-vn",
        # Keep audio time equal to video time when the audio stream starts late.
        "-af", "aresample=async=1:first_pts=0",
        "-acodec", "pcm_s16le",
        "-ar", "16000",
        "-ac", "1",
        output_wav_path,
    ]

    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg audio extraction failed: {result.stderr.decode('utf-8', errors='ignore')}")

    return output_wav_path


def _rate(text) -> float:
    num, _, den = (text or "0/1").partition("/")
    try:
        return float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0


def _stream_fps(stream: dict) -> float:
    """Nominal frame rate; variable-rate recordings can report a bogus r_frame_rate like 90000."""
    nominal, average = _rate(stream.get("r_frame_rate")), _rate(stream.get("avg_frame_rate"))
    if nominal > 125 or (average and nominal > average * 1.5):
        nominal = average
        for standard in (23.976, 24, 25, 29.97, 30, 50, 59.94, 60):
            if abs(average - standard) < 0.6:
                nominal = {23.976: 24000 / 1001, 29.97: 30000 / 1001, 59.94: 60000 / 1001}.get(standard, float(standard))
    return nominal or 30.0


def get_video_info(video_path: str) -> dict:
    """
    Retrieves video metadata (duration, width, height, fps) using ffprobe.
    """
    cmd = [
        get_ffprobe_bin(),
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        video_path,
    ]

    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode != 0:
        # Fallback default info if ffprobe fails
        return {"duration": 0.0, "width": 1920, "height": 1080, "fps": 30.0, "has_audio": True}

    data = json.loads(result.stdout.decode("utf-8", errors="ignore"))
    format_info = data.get("format", {})
    duration = float(format_info.get("duration", 0.0))

    width = 1920
    height = 1080
    fps = 30.0
    for stream in data.get("streams", []):
        if stream.get("codec_type") == "video":
            width = int(stream.get("width", 1920))
            height = int(stream.get("height", 1080))
            fps = _stream_fps(stream)
            # Phones store portrait video as landscape + a rotation flag. FFmpeg and
            # browsers apply it on decode, so report the size people actually see.
            rotation = next((d["rotation"] for d in stream.get("side_data_list", []) if "rotation" in d),
                            (stream.get("tags") or {}).get("rotate", 0))
            if int(float(rotation)) % 180:
                width, height = height, width
            break

    has_audio = any(s.get("codec_type") == "audio" for s in data.get("streams", []))
    return {"duration": duration, "width": width, "height": height, "fps": fps or 30.0, "has_audio": has_audio}
