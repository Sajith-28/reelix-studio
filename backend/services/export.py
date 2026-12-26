"""
REELIX — export pipeline

  source → rough cut (frame-exact video, click-free audio joins)
         → captions behind the person (roto) → captions in front → MP4

plus the hand-off files an editor drops into Premiere Pro or DaVinci Resolve.
"""

import io
import os
import shutil
import subprocess
import tempfile
import uuid
import wave
import zipfile
from urllib.parse import quote
from xml.sax.saxutils import escape

import numpy as np

from services.audio import get_ffmpeg_bin, get_video_info
from services.jobs import UserError
from services.rendering import render_captioned_video
from services.roto import composite_behind_person, roto_style, split_roto
from services.srt import generate_srt_content
from services.timeline import edited_captions, keep_ranges, kept_seconds

AUDIO_RATE = 48000
FADE = 0.004  # seconds; hides the click at every join


def _run(cmd: list, what: str) -> None:
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode:
        raise RuntimeError(f"{what} failed: {r.stderr.decode('utf-8', 'ignore')[-600:]}")


def join_audio(samples, keeps: list, fps: float):
    """Concatenates the kept ranges sample-accurately with a tiny fade on both sides of each join."""
    fade = int(AUDIO_RATE * FADE)
    ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None]
    parts = []
    for i, (a, b) in enumerate(keeps):
        s, e = round(a / fps * AUDIO_RATE), round(b / fps * AUDIO_RATE)
        part = np.zeros((e - s, samples.shape[1]), dtype=np.float32)
        have = samples[s:min(e, len(samples))]
        part[:len(have)] = have
        if len(part) > 2 * fade:
            if i:
                part[:fade] *= ramp
            if i < len(keeps) - 1:
                part[-fade:] *= ramp[::-1]
        parts.append(part)
    return np.concatenate(parts)


def render_rough_cut(video_path: str, keeps: list, info: dict, work_dir: str) -> str:
    """A near-lossless intermediate with the cuts applied."""
    fps = info["fps"]
    out = os.path.join(work_dir, "cut.mov")
    # Numbering frames after `fps` keeps variable-rate phone footage in sync with the audio.
    select = "+".join(f"between(n,{a},{b - 1})" for a, b in keeps)
    video_filter = f"fps={fps}:start_time=0,select='{select}',setpts=N/({fps})/TB"
    cmd = [get_ffmpeg_bin(), "-y", "-v", "error", "-i", video_path]
    if info.get("has_audio"):
        src, cut = os.path.join(work_dir, "src.wav"), os.path.join(work_dir, "cut.wav")
        _run([get_ffmpeg_bin(), "-y", "-v", "error", "-i", video_path, "-vn", "-af", "aresample=async=1:first_pts=0",
              "-ac", "2", "-ar", str(AUDIO_RATE), "-c:a", "pcm_s16le", src], "Audio extraction")
        with wave.open(src, "rb") as wf:
            samples = np.frombuffer(wf.readframes(wf.getnframes()), np.int16).reshape(-1, 2)
        joined = join_audio(samples, keeps, fps)
        with wave.open(cut, "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(AUDIO_RATE)
            wf.writeframes(np.clip(joined, -32768, 32767).astype(np.int16).tobytes())
        os.remove(src)
        cmd += ["-i", cut, "-map", "0:v:0", "-map", "1:a:0", "-c:a", "copy"]
    else:
        cmd += ["-map", "0:v:0"]
    _run(cmd + ["-vf", video_filter, "-r", str(fps), "-c:v", "libx264", "-preset", "veryfast", "-crf", "12",
                "-pix_fmt", "yuv420p", out], "Rough cut")
    return out


def export_video(video_path, captions, style, cuts, resolution, output_dir, progress=lambda p, s: None) -> str:
    """Renders the finished MP4 and returns its path."""
    info = get_video_info(video_path)
    fps = info["fps"]
    active = [c for c in cuts or [] if c.get("enabled", True)]
    final = os.path.join(output_dir, f"reelix_export_{uuid.uuid4().hex[:8]}.mp4")
    with tempfile.TemporaryDirectory(dir=output_dir, prefix="work_") as work:
        source = video_path
        if active:
            progress(5, "Applying the rough cut")
            keeps = keep_ranges(cuts, info["duration"], fps)
            source = render_rough_cut(video_path, keeps, info, work)
            captions = edited_captions(captions, cuts, info["duration"], fps)
            info = {**info, "duration": kept_seconds(keeps, fps)}

        behind, front = split_roto(captions, style)
        if behind:
            progress(25, "Rendering text for behind the person")
            text = render_captioned_video(source, behind, roto_style(style), work, "original")
            merged = os.path.join(work, "roto.mp4")
            source = composite_behind_person(source, text, behind, info, merged,
                                             lambda p: progress(35 + 45 * p, "Rotoscoping the person"))
        if front or not behind or resolution != "original":
            progress(82 if behind else 45, "Burning in captions")
            source = render_captioned_video(source, front, style, work, resolution)
        progress(97, "Finishing")
        shutil.move(source, final)
    return final


def export_overlay(video_path, captions, style, cuts, output_dir, progress=lambda p, s: None) -> str:
    """Captions alone on a transparent ProRes 4444 clip, to lay over an edit in Premiere or Resolve."""
    if style.get("renderer") == "negative" or style.get("mixBlendMode") == "difference":
        raise UserError("This style recolours the video underneath, so it cannot be a transparent overlay. Pick another template or export the MP4.")
    info = get_video_info(video_path)
    duration = info["duration"]
    if any(c.get("enabled", True) for c in cuts or []):
        keeps = keep_ranges(cuts, duration, info["fps"])
        captions, duration = edited_captions(captions, cuts, duration, info["fps"]), kept_seconds(keeps, info["fps"])
    progress(20, "Rendering transparent captions")
    behind, front = split_roto(captions, style)
    # Both groups go on one clip; the masking behind the person is then done in the editor.
    path = render_captioned_video(video_path, front, style, output_dir, "original",
                                  overlay_seconds=duration, extra=(behind, roto_style(style)) if behind else None)
    return path


# ───────────────────────────── Premiere / Resolve XML ─────────────────────────────

def premiere_xml(name: str, media_name: str, keeps: list, info: dict) -> str:
    """Final Cut Pro 7 XML (xmeml 5): the format Premiere Pro and Resolve both import as a sequence."""
    fps, total = info["fps"], round(info["duration"] * info["fps"])
    base = round(fps)
    rate = f"<rate><timebase>{base}</timebase><ntsc>{'TRUE' if abs(fps - base) > 0.005 else 'FALSE'}</ntsc></rate>"
    length = sum(b - a for a, b in keeps)
    url = "file://localhost/" + quote(media_name)
    audio_media = "<audio><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics><channelcount>2</channelcount></audio>"
    file_full = (f'<file id="file-1"><name>{escape(media_name)}</name><pathurl>{escape(url)}</pathurl>{rate}<duration>{total}</duration>'
                 f'<media><video><samplecharacteristics>{rate}<width>{info["width"]}</width><height>{info["height"]}</height></samplecharacteristics></video>'
                 f'{audio_media if info.get("has_audio") else ""}</media></file>')
    tracks = {"v": [], "a1": [], "a2": []}
    kinds = ["v"] + (["a1", "a2"] if info.get("has_audio") else [])
    pos = 0
    for i, (a, b) in enumerate(keeps, 1):
        links = "".join(
            f"<link><linkclipref>{k}-{i}</linkclipref><mediatype>{'video' if k == 'v' else 'audio'}</mediatype>"
            f"<trackindex>{2 if k == 'a2' else 1}</trackindex><clipindex>{i}</clipindex></link>" for k in kinds)
        for k in kinds:
            file_ref = file_full if (i == 1 and k == "v") else '<file id="file-1"/>'
            source = "" if k == "v" else f"<sourcetrack><mediatype>audio</mediatype><trackindex>{k[1]}</trackindex></sourcetrack>"
            tracks[k].append(
                f'<clipitem id="{k}-{i}"><name>{escape(media_name)}</name><enabled>TRUE</enabled><duration>{total}</duration>{rate}'
                f"<start>{pos}</start><end>{pos + b - a}</end><in>{a}</in><out>{b}</out>{file_ref}{source}{links}</clipitem>")
        pos += b - a
    audio = "".join(f"<track>{''.join(tracks[k])}</track>" for k in kinds[1:])
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n<xmeml version="5"><sequence id="reelix-sequence"><name>{escape(name)}</name>'
            f"<duration>{length}</duration>{rate}<media><video><format><samplecharacteristics>{rate}<width>{info['width']}</width>"
            f"<height>{info['height']}</height><pixelaspectratio>square</pixelaspectratio></samplecharacteristics></format>"
            f"<track>{''.join(tracks['v'])}</track></video><audio><numOutputChannels>2</numOutputChannels>{audio}</audio></media></sequence></xmeml>\n")


def premiere_package(video_path, media_name, name, captions, cuts) -> bytes:
    """ZIP with the cut sequence (XML), retimed captions (SRT) and import steps."""
    info = get_video_info(video_path)
    keeps = keep_ranges(cuts, info["duration"], info["fps"])
    readme = (
        "REELIX rough cut\n\n"
        "Premiere Pro\n"
        f"1. Put {media_name} in this folder.\n"
        "2. File > Import > rough-cut.xml. If Premiere asks for the media, point it to the original video.\n"
        "3. File > Import > captions.srt, then drag it onto the sequence. It already matches the cut.\n\n"
        "DaVinci Resolve\n"
        "File > Import > Timeline > rough-cut.xml, then import captions.srt into the media pool.\n\n"
        "Every cut is a normal edit: drag a clip edge to bring trimmed footage back.\n")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("rough-cut.xml", premiere_xml(name, media_name, keeps, info))
        z.writestr("captions.srt", generate_srt_content(edited_captions(captions, cuts, info["duration"], info["fps"])))
        z.writestr("HOW-TO-IMPORT.txt", readme)
    return buf.getvalue()
