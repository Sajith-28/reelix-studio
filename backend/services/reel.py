"""
REELIX — the main line of a project: which recordings are on it, in which order, and the finished cut made of them.

All recordings of a project stand one behind the other on ONE row of frames ("the reel"): the first recording from frame 0, everything
added later after it. Cuts, words, clips by hand and sound levels are all kept in frames (or seconds) of the reel, so they stay valid when
clips change places. `p["order"]` lists the blocks of the reel in the order they are played; without it that is the reel itself.

The cut is put together from short pieces, each encoded once and kept, so a change only costs the pieces that are new.
frontend/src/lib/timeline.js works with the same frames and the same order: change both together.
"""

import glob
import hashlib
import os
import pickle
import subprocess
import time
import wave
from fractions import Fraction

import numpy as np

from services import cutter, host, stop
from services.audio import get_ffmpeg_bin, get_video_info
from services.host import MAX_LONG_SIDE

GRID = 150  # frames: a piece never crosses a multiple of this, so trimming a long clip renews only its end
SAME = 0.02  # shapes closer than this count as equal
KEEP = 4  # cuts whose pieces are kept, for going back


def fps_of(p):
    return Fraction(*p["fps"])


def recordings(p):
    """[{id, file, first, frames, transfer, …}]: everything that can be on the main line."""
    return [{"id": "main", "file": p["source"], "first": 0, "frames": p["total_frames"], "transfer": p.get("transfer") or "", "name": p.get("filename") or "", "heard": True}, *(p.get("added") or [])]


def length(p):
    return p["total_frames"] + sum(m["frames"] for m in p.get("added") or [])


def own_words(p):
    """The words of the first recording: cuts are only looked for there."""
    end = p["total_frames"] / float(fps_of(p))
    return [w for w in p["words"] if w["start"] < end - 1e-6] if p.get("added") else p["words"]


def blocks(order, total):
    """A usable order: every frame of the reel exactly once. What is missing in `order` comes after it."""
    out, free = [], np.ones(total, dtype=bool)
    for r in order or []:
        try:
            a, b = max(0, int(r[0])), min(total, int(r[1]))
        except (TypeError, ValueError, IndexError):
            continue
        while a < b:  # only what was not there before
            if not free[a]:
                a += 1
                continue
            e = a + int(np.argmin(free[a:b])) if not free[a:b].all() else b
            out.append([a, e])
            free[a:e] = False
            a = e
    edges = np.flatnonzero(np.diff(np.concatenate([[0], free.astype(np.int8), [0]])))
    out += [[int(a), int(b)] for a, b in zip(edges[::2], edges[1::2])]
    joined = []
    for a, b in out:
        if joined and joined[-1][1] == a:
            joined[-1][1] = b
        else:
            joined.append([a, b])
    return joined


def place(order, total, first, last, before=None, after=None):
    """The order with frames [first, last) moved right before frame `before`, or right after frame `after`; to the end without either."""
    at, out, done = before if before is not None else None if after is None else after + 1, [], False
    for a, b in blocks(order, total):
        for x, y in ((a, min(b, first)), (max(a, last), b)):
            if y <= x:
                continue
            if not done and at is not None and (x <= at < y if before is not None else x < at <= y):
                out += [[p, q] for p, q in ((x, at), (first, last), (at, y)) if q > p]
                done = True
            else:
                out.append([x, y])
    return blocks(out if done else [*out, [first, last]], total)


def in_order(keep, order):
    """[(first, last)] of the frames that stay, as they are played."""
    out = []
    for a, b in blocks(order, len(keep)):
        edges = np.flatnonzero(np.diff(np.concatenate([[0], keep[a:b].astype(np.int8), [0]])))
        for x, y in zip(edges[::2], edges[1::2]):
            if out and out[-1][1] == a + x:
                out[-1] = (out[-1][0], int(a + y))
            else:
                out.append((int(a + x), int(a + y)))
    return out


# ───────────────────────────── pictures ─────────────────────────────

def size_of(p):
    """Width and height of the cut."""
    w, h = p["width"], p["height"]
    k = min(1.0, MAX_LONG_SIDE / max(w, h))
    return int(w * k / 2 + 1e-6) * 2, int(h * k / 2 + 1e-6) * 2


def fitted(width, height, w, h):
    """Filter that puts an added recording of another shape into the frame, whole, over a soft copy of itself."""
    if abs(width / height - w / h) < SAME * w / h:
        return f"scale={w}:{h}:flags=lanczos,setsar=1"
    return (f"split[a][b];[a]scale={w // 4}:{h // 4}:force_original_aspect_ratio=increase,crop={w // 4}:{h // 4},gblur=sigma=12,eq=brightness=-0.12,scale={w}:{h}:flags=bilinear,setsar=1[back];"
            f"[b]scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,setsar=1[whole];[back][whole]overlay=(W-w)/2:(H-h)/2:format=auto")


def picture(p, m, spans, long_side=MAX_LONG_SIDE, size=None, pad="[0:v:0]", skipped=0):
    """The filter for frames `spans` of the reel, all of recording `m`, in the size of the cut. `skipped`: frames the reading leaves out at the start."""
    local = [(a - m["first"] - skipped, b - m["first"] - skipped) for a, b in spans]
    if m["id"] == "main":
        return cutter.picture_filter(local, fps_of(p), m["transfer"], long_side, pad) + (f",scale={size[0]}:{size[1]}:flags=lanczos" if size else "")
    w, h = size or size_of(p)
    return cutter.picture_filter(local, fps_of(p), m["transfer"], max(w, h) * 2, pad) + "," + fitted(m["width"], m["height"], w, h)


def runs(p, segments):
    """The segments in stretches that one reading of a recording can deliver: [(recording, segments)]."""
    media, out = recordings(p), []
    for a, b in segments:
        for m in media:  # a segment can reach from one recording into the next
            x, y = max(a, m["first"]), min(b, m["first"] + m["frames"])
            if y <= x:
                continue
            if out and out[-1][0]["id"] == m["id"] and out[-1][1][-1][1] <= x:
                out[-1][1].append((x, y))
            else:
                out.append((m, [(x, y)]))
    return out


def whole_picture(p, folder, long_side, size):
    """(inputs, filter graph ending in [cut]) for all pictures of the cut from the recordings themselves: the 4K export."""
    parts = runs(p, p["segments"])
    inputs, graph = [], []
    for n, (m, spans) in enumerate(parts):
        inputs += ["-hwaccel", "auto", "-i", os.path.join(folder, m["file"])]
        text = picture(p, m, spans, long_side, size, f"[{n}:v:0]")
        for name in ("a", "b", "back", "whole"):
            text = text.replace(f"[{name}]", f"[{name}{n}]")
        graph.append(f"{text},format=yuv420p[part{n}]")
    joined = "".join(f"[part{n}]" for n in range(len(parts)))
    return inputs, ";".join(graph) + f";{joined}concat=n={len(parts)}:v=1:a=0[cut]"


# ───────────────────────────── pieces ─────────────────────────────

def pieces(p, segments):
    """The short stretches the cut consists of: [(recording, first, last)] in the order they are played."""
    out = []
    for m, spans in runs(p, segments):
        for a, b in spans:
            while a < b:
                e = min(b, m["first"] + ((a - m["first"]) // GRID + 1) * GRID)
                out.append((m, a, e))
                a = e
    return out


def _file(folder, p, m, a, b):
    w, h = size_of(p)
    key = hashlib.md5(f"1|{m['file']}|{a - m['first']}|{b - m['first']}|{w}x{h}|{p['fps']}|{m['transfer']}".encode()).hexdigest()[:16]
    return os.path.join(folder, f"{key}.mp4")


LEAD = 20  # frames read before the first one that is needed: right after a jump the first pictures can be a repeat


def _encode(p, uploads, folder, m, spans, report):
    """Encodes pieces of one recording. Places far from each other are read one by one, and nothing before, between or after them."""
    near, far = [], round(8 * float(fps_of(p)))
    for a, b in spans:
        if near and a - near[-1][-1][1] < far:
            near[-1].append((a, b))
        else:
            near.append([(a, b)])
    total, done = sum(b - a for a, b in spans), 0
    for part in near:
        count = sum(b - a for a, b in part)
        _read(p, uploads, folder, m, part, lambda f, done=done, count=count: report((done + f * count) / total))
        done += count


def _read(p, uploads, folder, m, spans, report):
    fps, source = fps_of(p), os.path.join(uploads, m["file"])
    if not os.path.isfile(source):
        raise ValueError(f"The original video{' ' + m['name'] if m['id'] != 'main' else ''} was deleted from the uploads folder, so clips of it can no longer be changed. "
                         "Titles, pictures and the Full HD export still work. Upload the video again to change the cut.")
    at, n = [], 0
    for a, b in spans:
        at.append(n)
        n += b - a
    skipped = max(0, spans[0][0] - m["first"] - LEAD)
    length_ = (spans[-1][1] - m["first"] - skipped + LEAD) * fps.denominator / fps.numerator
    seek = [*(["-ss", f"{skipped * fps.denominator / fps.numerator:.6f}"] if skipped else []), "-t", f"{length_:.6f}"]
    work = os.path.join(folder, f"new_{os.getpid()}_{time.time_ns()}")
    os.makedirs(work)
    try:
        script = os.path.join(work, "graph.txt")
        with open(script, "w", encoding="ascii") as f:
            f.write(f"{picture(p, m, spans, skipped=skipped)},format=yuv420p[v]")
        colours = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"] if any(cutter.tone_map(x["transfer"]) for x in recordings(p)) else []
        cmd = [*host.ffmpeg(), "-y", "-v", "error", "-progress", "pipe:1", "-nostats", *(host.reading() or ["-hwaccel", "auto"]), *seek, "-i", source, "-/filter_complex", script, "-map", "[v]",
               "-r", f"{fps.numerator}/{fps.denominator}", *host.h264("veryfast", 16), "-g", "15", "-bf", "0",  # short GOP: the editor scrubs this file frame by frame
               "-force_key_frames", ",".join(f"{max(0.0, (k - 0.5) / float(fps)):.5f}" for k in at), *colours,
               "-f", "segment", "-segment_format", "mp4", "-segment_frames", ",".join(map(str, at[1:] or [n + 1])), "-reset_timestamps", "1", os.path.join(work, "%05d.mp4")]
        with open(os.path.join(work, "log"), "wb+") as log:
            proc = stop.watch(subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=log, text=True))
            for line in proc.stdout:
                if line.startswith("frame="):
                    report(min(1.0, int(line.split("=")[1]) / max(1, n)))
            code = proc.wait()
            stop.check()
            log.seek(0)
            detail = log.read().decode("utf-8", "ignore")[-600:]
        made = sorted(glob.glob(os.path.join(work, "*.mp4")))
        if code or len(made) != len(spans):
            raise RuntimeError(f"FFmpeg could not cut the video: {detail or f'{len(made)} of {len(spans)} pieces'}")
        for path, (a, b) in zip(made, spans):
            os.replace(path, _file(folder, p, m, a, b))
    finally:
        for f in glob.glob(os.path.join(work, "*")):
            os.remove(f)
        os.rmdir(work)


def sound(p, uploads, segments):
    """The sound of the cut. A recording without any is silent."""
    fps, parts = float(fps_of(p)), recordings(p)
    used = [m for m in parts if any(a < m["first"] + m["frames"] and b > m["first"] for a, b in segments)]
    pcm = np.zeros((round((parts[-1]["first"] + parts[-1]["frames"]) * cutter.RATE / fps) + 1, 2), np.int16)
    for m in used:
        path = os.path.join(uploads, m["file"])
        if m.get("silent") or not os.path.isfile(path):
            continue
        own, at = cutter._pcm(path), round(m["first"] * cutter.RATE / fps)
        end = min(len(pcm), at + round(m["frames"] * cutter.RATE / fps), at + len(own))
        pcm[at:end] = own[:end - at]
    return cutter.cut_audio(pcm, segments, fps)


def render(p, uploads, out_path, report=lambda f: None):
    """Writes the cut for p["segments"] and returns its waveform."""
    folder = os.path.join(uploads, f"pieces_{p['job_id']}")
    os.makedirs(folder, exist_ok=True)
    wanted = [(m, a, b, _file(folder, p, m, a, b)) for m, a, b in pieces(p, p["segments"])]
    new = {f: (m, a, b) for m, a, b, f in wanted if not os.path.isfile(f)}
    total, done = max(1, sum(b - a for _, a, b in new.values())), 0
    for m in recordings(p):
        spans = sorted((a, b) for x, a, b in new.values() if x["id"] == m["id"])
        if not spans:
            continue
        count = sum(b - a for a, b in spans)
        _encode(p, uploads, folder, m, spans, lambda f, done=done, count=count: report(0.92 * (done + f * count) / total))
        done += count
    pcm = sound(p, uploads, p["segments"]) if p["has_audio"] else np.zeros((0, 2), np.int16)
    report(0.95)
    base, fps = os.path.splitext(out_path)[0], fps_of(p)
    listing, wav = base + ".list.txt", base + ".wav"
    try:
        with open(listing, "w", encoding="utf-8") as f:
            f.write("ffconcat version 1.0\n" + "".join(f"file '{os.path.abspath(path).replace(os.sep, '/')}'\nduration {(b - a) * fps.denominator / fps.numerator:.6f}\n" for _, a, b, path in wanted))
        cmd = [get_ffmpeg_bin(), "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", listing]
        if p["has_audio"]:
            with wave.open(wav, "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(cutter.RATE)
                w.writeframes(pcm.tobytes())
            cmd += ["-i", wav, "-map", "1:a", "-c:a", "aac", "-b:a", "256k"]
        proc = stop.watch(subprocess.Popen([*cmd, "-map", "0:v:0", "-c:v", "copy", "-movflags", "+faststart", out_path], stderr=subprocess.PIPE))
        detail = proc.communicate()[1].decode("utf-8", "ignore")
        stop.check()
        if proc.returncode:
            raise RuntimeError(f"FFmpeg could not join the cut: {detail[-600:]}")
    finally:
        for f in (listing, wav):
            if os.path.exists(f):
                os.remove(f)
    # Pieces of the last few cuts stay, so going back costs nothing; older ones make room.
    names = [os.path.basename(f) for *_, f in wanted]
    p["pieces"] = [names, *(p.get("pieces") or [])][:KEEP]
    kept = {n for cut in p["pieces"] for n in cut}
    for path in glob.glob(os.path.join(folder, "*.mp4")):
        if os.path.basename(path) not in kept:
            try:
                os.remove(path)
            except OSError:
                pass
    report(1.0)
    return cutter.peaks(pcm)


# ───────────────────────────── the people in it ─────────────────────────────

def _numbers(segments):
    """The frame of the reel behind every frame of the cut."""
    return np.concatenate([np.arange(a, b) for a, b in segments]) if segments else np.zeros(0, int)


def _read_people(path):
    try:
        with open(path, "rb") as f:
            return pickle.load(f)  # written by this app only
    except (OSError, EOFError, pickle.UnpicklingError, ValueError):
        return {}


def _write_people(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "wb") as f:
        pickle.dump(data, f)
    os.replace(path + ".tmp", path)


def recall_people(p, uploads, cache):
    """Fills the cut-outs of a new cut with everything that was cut out before: clips that only moved need no work again."""
    known, have = _read_people(os.path.join(uploads, f"pieces_{p['job_id']}", "people")), _read_people(cache)
    if known:
        found = {n: known[f] for n, f in enumerate(_numbers(p["segments"]).tolist()) if f in known and n not in have}
        if found:
            _write_people(cache, {**have, **found})


def remember_people(p, uploads, cache):
    """Keeps the cut-outs by their place in the recordings, where later cuts find them."""
    path, frames = os.path.join(uploads, f"pieces_{p['job_id']}", "people"), _numbers(p["segments"])
    known, have = _read_people(path), _read_people(cache)
    new = {int(frames[n]): m for n, m in have.items() if n < len(frames) and int(frames[n]) not in known}
    if new:
        _write_people(path, {**known, **new})


# ───────────────────────────── adding ─────────────────────────────

STILL = 10  # seconds a photo can be pulled out to


def recording(p, uploads, name, title):
    """What the reel needs to know about a file that was just added: a photo becomes a still video first."""
    path, fps = os.path.join(uploads, name), fps_of(p)
    if os.path.splitext(name)[1].lower() in (".jpg", ".jpeg", ".png", ".webp"):
        w, h = size_of(p)
        still = os.path.splitext(name)[0] + ".still.mp4"
        from PIL import Image
        with Image.open(path) as im:
            shape = im.size
        done = subprocess.run([get_ffmpeg_bin(), "-y", "-v", "error", "-i", path, "-filter_complex",  # drawn once, then held
                               f"[0:v]format=rgba,{fitted(*shape, w, h)},scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
                               f"loop=loop=-1:size=1:start=0,setpts=N*{fps.denominator}/{fps.numerator}/TB,trim=end_frame={int(STILL * fps)}[v]", "-map", "[v]",
                               "-r", f"{fps.numerator}/{fps.denominator}", "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
                               "-crf", "15", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", os.path.join(uploads, still)], capture_output=True)
        if done.returncode:
            raise ValueError("This photo could not be read. Try another file.")
        os.remove(path)
        return {"file": still, "name": title, "frames": int(STILL * fps), "width": w, "height": h, "transfer": "", "silent": True, "photo": True, "heard": True}
    info = get_video_info(path)
    if not info.get("duration") or not info.get("has_video", True):
        raise ValueError(f"{title or 'This file'} could not be read as a video.")
    return {"file": name, "name": title, "frames": max(1, int(info["duration"] * float(fps))), "width": info["width"], "height": info["height"], "transfer": info.get("transfer", ""),
            "silent": not info.get("has_audio", True), "photo": False, "heard": not info.get("has_audio", True)}
