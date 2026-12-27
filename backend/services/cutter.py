"""REELIX — renders the keep-list to a cut master, and writes the same edit as Premiere / Resolve XML."""

import os
import subprocess
import wave
from fractions import Fraction
from urllib.parse import quote
from xml.sax.saxutils import escape

import numpy as np

from services import host, stop
from services.audio import get_ffmpeg_bin
from services.host import MAX_LONG_SIDE

RATE = 48000
STANDARD_FPS = [Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001), Fraction(30),
                Fraction(50), Fraction(60000, 1001), Fraction(60)]


def edit_fps(fps: float) -> Fraction:
    """Constant frame rate for the edit. Phone footage is variable: snap to the closest standard rate."""
    if not fps or fps <= 0:
        return Fraction(30)
    best = min(STANDARD_FPS, key=lambda s: abs(float(s) - fps))
    if abs(float(best) - fps) / fps < 0.03:
        return best
    return Fraction(60) if fps > 60 else Fraction(fps).limit_denominator(1001)


def _pcm(video_path):
    p = subprocess.run([get_ffmpeg_bin(), "-v", "error", "-i", video_path, "-map", "0:a:0", "-af",
                        "aresample=async=1:first_pts=0", "-ac", "2", "-ar", str(RATE), "-f", "s16le", "-"],
                       capture_output=True)
    return np.frombuffer(p.stdout[: len(p.stdout) // 4 * 4], dtype=np.int16).reshape(-1, 2)


def cut_audio(pcm, segments, fps, fade=0.004):
    """Joins the kept ranges sample-accurately with 4 ms ramps at each joint so cuts never click."""
    n_fade = int(RATE * fade)
    ramp = np.linspace(0, 1, n_fade, dtype=np.float32)[:, None]
    out, done, frames = [], 0, 0
    for k, (a, b) in enumerate(segments):
        frames += b - a
        length = round(frames * RATE / fps) - done  # from the running total: no drift over many cuts
        start = round(a * RATE / fps)
        part = pcm[start:start + length].astype(np.float32)
        if len(part) < length:
            part = np.concatenate([part, np.zeros((length - len(part), 2), np.float32)])
        if length > n_fade * 2:
            if k > 0:
                part[:n_fade] *= ramp
            if k < len(segments) - 1:
                part[-n_fade:] *= ramp[::-1]
        out.append(part.astype(np.int16))
        done += length
    return np.concatenate(out) if out else np.zeros((0, 2), np.int16)


def peaks(pcm, count=None):
    """0…1 loudness per timeline bar for the real waveform: fine enough to see single words when the timeline is zoomed in."""
    if not len(pcm):
        return []
    count = count or int(min(4000, max(600, len(pcm) / RATE * 25)))
    mono = np.abs(pcm.astype(np.float32)).max(axis=1)
    bars = [float(c.max()) if len(c) else 0.0 for c in np.array_split(mono, min(count, len(mono)))]
    top = max(max(bars), 1.0)
    return [round(b / top, 3) for b in bars]


def tone_map(transfer) -> str:
    """iPhones record HDR (HLG). Without this the picture turns grey and flat in a normal MP4. Tables: tools/make_hdr_luts.py."""
    name = {"arib-std-b67": "hlg.cube", "smpte2084": "pq.cube"}.get(transfer)
    if not name:
        return ""
    cube = os.path.join(os.path.dirname(os.path.abspath(__file__)), "luts", name).replace("\\", "/").replace(":", "\\:")
    return (f",scale=in_color_matrix=bt2020:in_range=tv:out_range=pc,format=gbrp10le,lut3d=file='{cube}':interp=tetrahedral,"
            "scale=out_color_matrix=bt709:out_range=tv,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv")


def picture_filter(segments, fps, transfer="", long_side=MAX_LONG_SIDE, pad="[0:v:0]") -> str:
    """Filter that keeps exactly the frames of `segments`, at most `long_side` large, in ordinary (BT.709) colours."""
    fps = Fraction(fps)

    # Balanced nesting keeps ffmpeg's expression parser happy with hundreds of cuts.
    def ors(items):
        if len(items) == 1:
            return f"between(n,{items[0][0]},{items[0][1] - 1})"
        m = len(items) // 2
        return f"({ors(items[:m])}+{ors(items[m:])})"
    return (f"{pad}fps={fps.numerator}/{fps.denominator}:start_time=0,select='{ors(segments)}',setpts=N*{fps.denominator}/{fps.numerator}/TB,"
            f"scale=w='min(iw,iw*{long_side}/max(iw,ih))':h='min(ih,ih*{long_side}/max(iw,ih))'"
            f":force_divisible_by=2:force_original_aspect_ratio=decrease:flags=lanczos,setsar=1{tone_map(transfer)}")


def render_cut(video_path, segments, fps: Fraction, out_path, has_audio=True, progress=None, transfer=""):
    """Writes the edited master. Returns waveform peaks."""
    base = os.path.splitext(out_path)[0]
    script, wav_path = base + ".filter.txt", base + ".wav"
    pcm = np.zeros((0, 2), np.int16)
    total = sum(b - a for a, b in segments)
    try:
        with open(script, "w", encoding="ascii") as f:
            f.write(f"{picture_filter(segments, fps, transfer)},format=yuv420p[v]")
        cmd = [*host.ffmpeg(), "-y", "-v", "error", "-progress", "pipe:1", "-nostats", *(host.reading() or ["-hwaccel", "auto"]), "-i", video_path]
        if has_audio:
            pcm = cut_audio(_pcm(video_path), segments, float(fps))
            with wave.open(wav_path, "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(RATE)
                w.writeframes(pcm.tobytes())
            cmd += ["-i", wav_path]
        cmd += ["-/filter_complex", script, "-map", "[v]"]
        if has_audio:
            cmd += ["-map", "1:a", "-c:a", "aac", "-b:a", "256k"]
        # Short GOP: the editor scrubs this file frame by frame.
        cmd += ["-r", f"{fps.numerator}/{fps.denominator}", *host.h264("veryfast", 16),
                "-g", "15", *(["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"] if tone_map(transfer) else []), "-movflags", "+faststart", out_path]
        err_path = base + ".log"
        with open(err_path, "wb") as err:
            proc = stop.watch(subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True))
            for line in proc.stdout:
                if progress and line.startswith("frame="):
                    progress(min(1.0, int(line.split("=")[1]) / max(1, total)))
            code = proc.wait()
        stop.check()
        with open(err_path, encoding="utf-8", errors="ignore") as f:
            detail = f.read()[-600:]
        os.remove(err_path)
        if code != 0:
            raise RuntimeError(f"FFmpeg could not cut the video: {detail}")
    finally:
        for p in (script, wav_path):
            if os.path.exists(p):
                os.remove(p)
    return peaks(pcm)


def premiere_xml(name, media, segments, fps: Fraction, width, height, has_audio=True):
    """
    Final Cut Pro 7 XML (File > Import in Premiere Pro, also DaVinci Resolve). Every clip points at the
    ORIGINAL footage at full quality, with handles, so each cut can still be slipped or extended.
    `media`: [{"path", "name", "first", "frames", "sound"}], the recordings on one row of frames; `segments` lie inside one of them each.
    """
    timebase = round(float(fps))
    rate = f"<rate><timebase>{timebase}</timebase><ntsc>{'TRUE' if fps.denominator != 1 else 'FALSE'}</ntsc></rate>"

    def whole(n):
        m = media[n - 1]
        url = "file://localhost/" + quote(os.path.abspath(m["path"]).replace("\\", "/").lstrip("/"))
        return (f'<file id="file-{n}"><name>{escape(m["name"])}</name><pathurl>{escape(url)}</pathurl>{rate}'
                f"<duration>{m['frames']}</duration><media><video><samplecharacteristics>{rate}<width>{width}</width>"
                f"<height>{height}</height></samplecharacteristics></video>"
                + ("<audio><samplecharacteristics><depth>16</depth><samplerate>48000</samplerate></samplecharacteristics>"
                   "<channelcount>2</channelcount></audio>" if has_audio and m.get("sound", True) else "") + "</media></file>")
    video, audio, pos, known = [], ([], []), 0, set()
    for k, (a, b) in enumerate(segments, 1):
        n = next(i for i, m in enumerate(media, 1) if m["first"] <= a < m["first"] + m["frames"])
        m = media[n - 1]
        a, b = a - m["first"], b - m["first"]
        end, heard = pos + b - a, has_audio and m.get("sound", True)
        links = "".join(
            f"<link><linkclipref>{ref}</linkclipref><mediatype>{kind}</mediatype><trackindex>{t}</trackindex><clipindex>{k}</clipindex></link>"
            for ref, kind, t in ([(f"v{k}", "video", 1)] + ([(f"a{k}", "audio", 1), (f"b{k}", "audio", 2)] if heard else [])))

        def clip(cid, file_tag, extra=""):
            return (f'<clipitem id="{cid}"><name>{escape(m["name"])}</name><enabled>TRUE</enabled><duration>{m["frames"]}</duration>'
                    f"{rate}<start>{pos}</start><end>{end}</end><in>{a}</in><out>{b}</out>{file_tag}{extra}{links}</clipitem>")
        video.append(clip(f"v{k}", f'<file id="file-{n}"/>' if n in known else whole(n)))
        known.add(n)
        for ch, tag in ((0, "a"), (1, "b")) if heard else ():
            audio[ch].append(clip(f"{tag}{k}", f'<file id="file-{n}"/>',
                                  f"<sourcetrack><mediatype>audio</mediatype><trackindex>{ch + 1}</trackindex></sourcetrack>"))
        pos = end
    tracks = ""
    if has_audio:
        tracks = ("<audio><numOutputChannels>2</numOutputChannels><format><samplecharacteristics><depth>16</depth>"
                  "<samplerate>48000</samplerate></samplecharacteristics></format>"
                  + "".join(f"<track>{''.join(c)}<outputchannelindex>{i + 1}</outputchannelindex></track>" for i, c in enumerate(audio))
                  + "</audio>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n<xmeml version="4"><sequence id="reelix-1">'
            f"<name>{escape(name)}</name><duration>{pos}</duration>{rate}<media><video><format><samplecharacteristics>{rate}"
            f"<width>{width}</width><height>{height}</height><pixelaspectratio>square</pixelaspectratio></samplecharacteristics></format>"
            f"<track>{''.join(video)}</track></video>{tracks}</media></sequence></xmeml>\n")
