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

from services import cutter, effects, host, stop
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


def absent(p, order):
    """Added recordings that `order` does not know: they were taken off the main line again, by going back."""
    if order is None:
        return []
    return [(m["first"], m["first"] + m["frames"]) for m in p.get("added") or [] if not any(int(a) < m["first"] + m["frames"] and int(b) > m["first"] for a, b in order)]


def order_of(p):
    return blocks(p.get("order"), length(p), absent(p, p.get("order")))


def blocks(order, total, without=()):
    """A usable order: every frame of the reel exactly once, except those in `without`. What is missing in `order` comes after it."""
    out, free = [], np.ones(total, dtype=bool)
    for a, b in without:
        free[a:b] = False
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


def place(order, total, first, last, before=None, after=None, without=()):
    """The order with frames [first, last) moved right before frame `before`, or right after frame `after`; to the end without either."""
    at, out, done = before if before is not None else None if after is None else after + 1, [], False
    for a, b in blocks(order, total, without):
        for x, y in ((a, min(b, first)), (max(a, last), b)):
            if y <= x:
                continue
            if not done and at is not None and (x <= at < y if before is not None else x < at <= y):
                out += [[p, q] for p, q in ((x, at), (first, last), (at, y)) if q > p]
                done = True
            else:
                out.append([x, y])
    return blocks(out if done else [*out, [first, last]], total, without)


def in_order(keep, order, without=()):
    """[(first, last)] of the frames that stay, as they are played."""
    out = []
    for a, b in blocks(order, len(keep), without):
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
    inputs, graph, joins, at, fps = [], [], [], 0, fps_of(p)
    parts = runs(p, p["segments"])
    for n, (m, spans) in enumerate(parts):
        inputs += ["-hwaccel", "auto", "-i", os.path.join(folder, m["file"])]
        text = picture(p, m, spans, long_side, size, f"[{n}:v:0]")
        for label in ("a", "b", "back", "whole"):
            text = text.replace(f"[{label}]", f"[{label}{n}]")
        graph.append(f"{text},format=yuv420p[part{n}]")
    graph.append("".join(f"[part{n}]" for n in range(len(parts))) + f"concat=n={len(parts)}:v=1:a=0[hard]")
    for what in stretches(p, p["segments"]):
        if what[0] != "clip":
            joins.append((at, what))
        at += what[4] if what[0] != "clip" else what[1][1] - what[1][0]
    if not joins:
        return inputs, ";".join(graph).replace("[hard]", "[cut]")
    # The transitions are made one after another and lie over the hard cuts: the recordings are read once, however many there are
    pieces_, clock, shown, n = os.path.join(folder, f"pieces_{p['job_id']}"), "0", [], sum(w[4] for _, w in joins)
    os.makedirs(pieces_, exist_ok=True)
    listing = os.path.join(pieces_, f"joins_{size[0]}.txt")
    with open(listing, "w", encoding="utf-8") as f:
        f.write("ffconcat version 1.0\n")
        for start, what in joins:
            path = _join_file(pieces_, p, what, size)
            if not os.path.isfile(path):
                _encode_join(p, folder, pieces_, what, size, long_side)
            f.write(f"file '{os.path.abspath(path).replace(os.sep, '/')}'\nduration {what[4] * fps.denominator / fps.numerator:.6f}\n")
            shown.append(f"between(n,{start},{start + what[4] - 1})")
    for start, what in reversed(joins):  # frame N of that film belongs to frame N + clock of the cut
        n -= what[4]
        clock = f"if(lt(N,{n + what[4]}),{start - n},{clock})"
    beat = f"settb={fps.denominator}/{fps.numerator}"  # one tick for every frame, so no time is ever rounded
    graph.append(f"[hard]{beat},setpts=N[under]")
    graph.append(f"[{len(parts)}:v:0]{beat},setpts='N+{clock}'[over]")
    graph.append(f"[under][over]overlay=enable='{'+'.join(shown)}'[cut]")
    return [*inputs, "-f", "concat", "-safe", "0", "-i", listing], ";".join(graph)


# ───────────────────────────── transitions ─────────────────────────────

KINDS = {"cross": "fade", "slide": "slideleft", "up": "slideup", "zoom": "fade", "blur": "hblur", "circle": "circleopen", "black": "fadeblack", "white": "fadewhite"}  # made by FFmpeg; the others are drawn by effects.py
LONGEST = 180  # frames of a transition or an animation


def tidy_joins(joins, total):
    """[[frame, kind, frames]]: the clip that `frame` belongs to comes in with this transition."""
    out = []
    for j in joins or []:
        try:
            at, kind, n = int(j[0]), str(j[1]), int(j[2])
        except (TypeError, ValueError, IndexError):
            continue
        if 0 <= at < total and (kind in KINDS or kind in effects.JOINS) and not any(x[0] == at for x in out):
            out.append([at, kind, min(LONGEST, max(4, n // 2 * 2))])
    return out


def tidy_moves(moves, total):
    """[[frame, "in" or "out", kind, frames]]: how the clip that `frame` belongs to comes in or goes out."""
    out = []
    for m in moves or []:
        try:
            at, side, kind, n = int(m[0]), str(m[1]), str(m[2]), int(m[3])
        except (TypeError, ValueError, IndexError):
            continue
        if 0 <= at < total and side in ("in", "out") and kind in effects.MOVES and not any(x[:2] == [at, side] for x in out):
            out.append([at, side, kind, min(LONGEST, max(3, n))])
    return out


def stretches(p, segments):
    """
    What is played, in order: ("clip", (first, last)), ("join", (a0, a1), (b0, b1), kind, frames) and ("move", (first, last), side, kind,
    frames). A transition takes half of its frames from the end of one clip and half from the start of the next, so the video stays as long
    as it is and nothing on it has to move. Both halves run at half speed meanwhile: nothing that was cut away can flash up. Where a clip
    has a transition, that takes the place of its animation. frontend/src/lib/timeline.js (seamsOf, movesOf) counts the same way.
    """
    total, cuts = length(p), []
    joins, moves = tidy_joins(p.get("joins"), total), tidy_moves(p.get("moves"), total)
    starts = {m["first"] for m in recordings(p)} | {int(f) for f in p.get("splits") or []}  # two recordings side by side are two clips, and so are two halves
    for a, b in segments:
        edges = [a, *sorted(f for f in starts if a < f < b), b]
        cuts += list(zip(edges, edges[1:]))
    halves, kinds = [0] * (len(cuts) + 1), {}
    for i in range(1, len(cuts)):
        (a0, a1), (b0, b1) = cuts[i - 1], cuts[i]
        j = next((j for j in joins if b0 <= j[0] < b1), None)
        if j:
            half = min(j[2] // 2, (a1 - a0) * 9 // 20, (b1 - b0) * 9 // 20)
            if half >= 2:
                halves[i], kinds[i] = half, j[1]
    out = []
    for i, (a, b) in enumerate(cuts):
        if halves[i]:
            h = halves[i]
            out.append(("join", (cuts[i - 1][1] - h, cuts[i - 1][1]), (a, a + h), kinds[i], 2 * h))
        a, b = a + halves[i], b - halves[i + 1]
        come, go = (next((m for m in moves if m[1] == side and cuts[i][0] <= m[0] < cuts[i][1]), None) if not halves[k] else None for side, k in (("in", i), ("out", i + 1)))
        first, last = come[3] if come else 0, go[3] if go else 0
        if first + last > b - a:  # both do not fit: they share the clip
            first, last = (b - a) * first // (first + last), (b - a) * last // (first + last)
        if first >= 2:
            out.append(("move", (a, a + first), "in", come[2], first))
            a += first
        end = b - last if last >= 2 else b
        if end > a:
            if out and out[-1][0] == "clip" and out[-1][1][1] == a:
                out[-1] = ("clip", (out[-1][1][0], end))
            else:
                out.append(("clip", (a, end)))
        if last >= 2:
            out.append(("move", (end, b), "out", go[2], last))
    return out


def _side(media, first):
    return next(x for x in media if x["first"] <= first < x["first"] + x["frames"])


def _slow(p, kind, frames, n, size):
    """One half of a transition, `n` 0 for the clip that goes. For "zoom" the camera pushes in on it and settles on the next one."""
    fps = fps_of(p)
    push = f"1+0.7*pow(min(1,on/{frames}),2)" if n == 0 else f"1+0.35*pow(1-min(1,on/{frames}),2)"
    zoom = f",zoompan=z='{push}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={size[0]}x{size[1]}:fps={fps.numerator}/{fps.denominator},setsar=1" if kind == "zoom" else ""
    return f",setpts=2*PTS,fps={fps.numerator}/{fps.denominator},tpad=stop=4:stop_mode=clone{zoom}"


def _blend(p, kind, frames):
    fps = fps_of(p)
    return f"xfade=transition={KINDS[kind]}:duration={frames * fps.denominator / fps.numerator:.6f}:offset=0,trim=end_frame={frames},setpts=N*{fps.denominator}/{fps.numerator}/TB,format=yuv420p"


# ───────────────────────────── pieces ─────────────────────────────

def pieces(p, segments):
    """The short stretches the cut consists of, in the order they are played: [(recording, first, last)], or ("join", …) and ("move", …) as in stretches()."""
    out = []
    for what in stretches(p, segments):
        if what[0] != "clip":
            out.append(what)
            continue
        for m, spans in runs(p, [what[1]]):
            for a, b in spans:
                while a < b:
                    e = min(b, m["first"] + ((a - m["first"]) // GRID + 1) * GRID)
                    out.append((m, a, e))
                    a = e
    return out


def _halves(what):
    """The frames a transition or an animation is made of: one or two ranges."""
    return what[1:3] if what[0] == "join" else what[1:2]


def _join_file(folder, p, what, size=None):
    media, w_h = recordings(p), size or size_of(p)
    sides = [(m["file"], a - m["first"], b - m["first"], m["transfer"]) for m, a, b in ((_side(media, side[0]), *side) for side in _halves(what))]
    return os.path.join(folder, hashlib.md5(f"4|{sides}|{what[0]}|{what[2] if what[0] == 'move' else ''}|{what[3]}|{what[4]}|{w_h}|{p['fps']}".encode()).hexdigest()[:16] + ".mp4")


def _encode_join(p, uploads, folder, what, size=None, long_side=MAX_LONG_SIDE):
    """The few frames in which one clip changes into the next, or comes in or goes out by itself."""
    media, fps, inputs, graph = recordings(p), fps_of(p), [], []
    drawn = what[0] == "move" or what[3] in effects.JOINS
    w, h = size or size_of(p)
    for n, (name, side) in enumerate(zip("xy", _halves(what))):
        m, (a, b) = _side(media, side[0]), side
        source = os.path.join(uploads, m["file"])
        if not os.path.isfile(source):
            raise ValueError("The original video was deleted from the uploads folder, so transitions and animations can no longer be made.")
        skipped = max(0, a - m["first"] - LEAD)
        inputs += [*(["-ss", f"{skipped * fps.denominator / fps.numerator:.6f}"] if skipped else []), "-t", f"{(b - m['first'] - skipped + LEAD) / float(fps):.6f}", "-i", source]
        text = picture(p, m, [(a, b)], long_side, size, f"[{n}:v:0]", skipped)
        for label in ("a", "b", "back", "whole"):
            text = text.replace(f"[{label}]", f"[{label}{n}]")
        slow = _slow(p, what[3], what[4], n, (w, h)) if what[0] == "join" else ",tpad=stop=4:stop_mode=clone"
        graph.append(f"{text},scale={w}:{h},setsar=1,format=yuv420p{slow},settb={fps.denominator}/{fps.numerator}[{name}]")
    out = _join_file(folder, p, what, size)
    colours = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"] if any(cutter.tone_map(x["transfer"]) for x in media) else []
    rate = f"{fps.numerator}/{fps.denominator}"
    made = ["-r", rate, "-frames:v", str(what[4]), *host.h264("veryfast", 16), "-g", "15", "-bf", "0", *colours, out + ".part.mp4"]
    if drawn:
        rgb = "scale=in_color_matrix=bt709:in_range=tv,format=bgr24"
        graph.append(f"[x][y]vstack=shortest=1,{rgb}[v]" if what[0] == "join" else f"[x]{rgb}[v]")
        read = stop.watch(subprocess.Popen([*host.ffmpeg(), "-v", "error", *inputs, "-filter_complex", ";".join(graph), "-map", "[v]", "-frames:v", str(what[4]), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL))
        done = stop.watch(subprocess.Popen([*host.ffmpeg(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", rate, "-i", "-",
                                            "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", *made], stdin=subprocess.PIPE, stderr=subprocess.PIPE))
        rows, seed, frame = h * len(_halves(what)), 1 + what[1][0] % 97, None
        try:
            for i in range(what[4]):
                raw = read.stdout.read(rows * w * 3)
                if len(raw) == rows * w * 3:
                    frame = np.frombuffer(raw, np.uint8).reshape(rows, w, 3)
                elif frame is None:
                    break
                stop.check()
                done.stdin.write((effects.join(what[3], frame[:h], frame[h:], i, what[4], seed) if what[0] == "join" else effects.move(what[3], frame, i, what[4], what[2] == "out", seed)).tobytes())
        except BrokenPipeError:
            pass  # the reason is in what the encoder said
        finally:
            read.stdout.close()
            if read.poll() is None:
                read.kill()
            read.wait()
    else:
        graph.append(f"[x][y]{_blend(p, what[3], what[4])}[v]")
        done = stop.watch(subprocess.Popen([*host.ffmpeg(), "-y", "-v", "error", *inputs, "-filter_complex", ";".join(graph), "-map", "[v]", *made], stderr=subprocess.PIPE))
    detail = done.communicate()[1].decode("utf-8", "ignore")
    stop.check()
    if done.returncode:
        raise RuntimeError(f"The {'transition' if what[0] == 'join' else 'animation'} could not be made: {detail[-500:]}")
    os.replace(out + ".part.mp4", out)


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
    wanted, joins = [], {}
    for what in pieces(p, p["segments"]):
        if what[0] in ("join", "move"):
            path = _join_file(folder, p, what)
            joins[path] = what
            wanted.append((None, 0, what[4], path))
        else:
            wanted.append((*what, _file(folder, p, *what)))
    new = {f: (m, a, b) for m, a, b, f in wanted if m and not os.path.isfile(f)}
    todo = [what for path, what in joins.items() if not os.path.isfile(path)]
    for n, what in enumerate(todo):
        report(0.3 * n / len(todo))
        _encode_join(p, uploads, folder, what)
    if todo:
        begin, inner = 0.3, report
        report = lambda f: inner(begin + (1 - begin) * f)  # noqa: E731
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

def _numbers(p):
    """The frame of the reel behind every frame of the cut; -1 inside a transition, where two are mixed."""
    parts = [np.arange(*what[1]) if what[0] == "clip" else np.full(what[4], -1) for what in stretches(p, p["segments"])]
    return np.concatenate(parts) if parts else np.zeros(0, int)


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
        found = {n: known[f] for n, f in enumerate(_numbers(p).tolist()) if f in known and n not in have}
        if found:
            _write_people(cache, {**have, **found})


def remember_people(p, uploads, cache):
    """Keeps the cut-outs by their place in the recordings, where later cuts find them."""
    path, frames = os.path.join(uploads, f"pieces_{p['job_id']}", "people"), _numbers(p)
    known, have = _read_people(path), _read_people(cache)
    new = {int(frames[n]): m for n, m in have.items() if n < len(frames) and frames[n] >= 0 and int(frames[n]) not in known}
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


# ───────────────────────────── speed, zoom, colour and fades of a clip ─────────────────────────────

COLOURS = {  # name → filter; the page shows the same thing with CSS while it is chosen (lib/treat.js)
    "warm": "colorchannelmixer=rr=1.07:gg=1.01:bb=0.9,eq=saturation=1.08",
    "cool": "colorchannelmixer=rr=0.92:gg=1.0:bb=1.1,eq=saturation=1.04",
    "vivid": "eq=saturation=1.35:contrast=1.08",
    "film": "eq=saturation=0.82:contrast=1.06:gamma=1.05,colorchannelmixer=rr=1.03:bb=0.94",
    "bright": "eq=brightness=0.05:gamma=1.12:saturation=1.05",
    "mono": "hue=s=0,eq=contrast=1.08",
}
FADE = 0.4  # seconds
PLAIN = {"speed": 1.0, "zoom": 1.0, "x": 0.5, "y": 0.5, "colour": "", "fade_in": "", "fade_out": ""}


def wishes(how):
    """What the editor asked for, inside sensible limits."""
    def num(k, lo, hi):
        try:
            v = float(how.get(k, PLAIN[k]))
        except (TypeError, ValueError):
            return PLAIN[k]
        return min(hi, max(lo, v)) if v == v else PLAIN[k]
    return {"speed": round(num("speed", 0.25, 4), 3), "zoom": round(num("zoom", 1, 3), 3), "x": round(num("x", 0, 1), 3), "y": round(num("y", 0, 1), 3),
            "colour": how.get("colour") if how.get("colour") in COLOURS else "", **{k: how.get(k) if how.get(k) in ("black", "white") else "" for k in ("fade_in", "fade_out")}}


def _tempo(speed):
    """atempo takes 0.5 to 2 at a time."""
    out = []
    while speed > 2.0 or speed < 0.5:
        step = 2.0 if speed > 2 else 0.5
        out.append(f"atempo={step}")
        speed /= step
    return ",".join([*out, f"atempo={speed:.5f}"])


def treated(p, uploads, first, last, how):
    """
    A new recording made of frames [first, last) of the reel with another speed, framing or colour. It is always made from the original,
    also when the clip is a treated one already, so nothing gets worse by changing one's mind. Returns (recording, its own [first, last)).
    """
    fps, w_h = fps_of(p), size_of(p)
    m = next(x for x in recordings(p) if x["first"] <= first < x["first"] + x["frames"])
    if m.get("made"):
        a0, speed0 = m["made"]["of"][0], m["made"]["speed"]
        first, last = a0 + round((first - m["first"]) * speed0), min(m["made"]["of"][1], a0 + round((last - m["first"]) * speed0))
        m = next(x for x in recordings(p) if x["first"] <= first < x["first"] + x["frames"])
    how, (w, h) = wishes(how), w_h
    source = os.path.join(uploads, m["file"])
    if not os.path.isfile(source):
        raise ValueError("The original video was deleted from the uploads folder, so this clip can no longer be changed.")
    frames = max(3, round((last - first) / how["speed"]))
    big = (int(w * how["zoom"] / 2) * 2, int(h * how["zoom"] / 2) * 2)
    skipped = max(0, first - m["first"] - LEAD)
    chain = [picture(p, m, [(first, last)], MAX_LONG_SIDE * how["zoom"], big, skipped=skipped)]
    if how["zoom"] > 1:
        chain.append(f"crop={w}:{h}:{round((big[0] - w) * how['x'])}:{round((big[1] - h) * how['y'])}")
    if how["speed"] != 1:
        chain.append(f"setpts=PTS/{how['speed']},fps={fps.numerator}/{fps.denominator}")
    if how["colour"]:
        chain.append(COLOURS[how["colour"]])
    seconds = frames / float(fps)
    edge = min(FADE, seconds / 3)
    if how["fade_in"]:
        chain.append(f"fade=t=in:st=0:d={edge:.3f}:color={how['fade_in']}")
    if how["fade_out"]:
        chain.append(f"fade=t=out:st={seconds - edge:.3f}:d={edge:.3f}:color={how['fade_out']}")
    name = f"added_{p['job_id']}_{hashlib.md5(f'{time.time_ns()}'.encode()).hexdigest()[:8]}.mp4"
    out = os.path.join(uploads, name)
    base = out[:-4]
    try:
        with open(base + ".txt", "w", encoding="ascii") as f:
            f.write(f"{','.join(chain)},tpad=stop_mode=clone:stop_duration=1,format=yuv420p[v]")
        cmd = [*host.ffmpeg(), "-y", "-v", "error", *(host.reading() or ["-hwaccel", "auto"]), *(["-ss", f"{skipped * fps.denominator / fps.numerator:.6f}"] if skipped else []),
               "-t", f"{(last - m['first'] - skipped + LEAD) / float(fps):.6f}", "-i", source]
        pcm = np.zeros((0, 2), np.int16) if m.get("silent") else sound(p, uploads, [(first, last)])
        if len(pcm):
            with wave.open(base + ".wav", "wb") as f:
                f.setnchannels(2)
                f.setsampwidth(2)
                f.setframerate(cutter.RATE)
                f.writeframes(pcm.tobytes())
            cmd += ["-i", base + ".wav"]
        cmd += ["-/filter_complex", base + ".txt", "-map", "[v]"]
        if len(pcm):
            quiet = [_tempo(how["speed"])] if how["speed"] != 1 else []
            quiet += [f"afade=t=in:st=0:d={edge:.3f}"] if how["fade_in"] else []
            quiet += [f"afade=t=out:st={seconds - edge:.3f}:d={edge:.3f}"] if how["fade_out"] else []
            cmd += ["-map", "1:a", "-af", ",".join([*quiet, "apad"]), "-c:a", "aac", "-b:a", "256k"]
        done = stop.watch(subprocess.Popen([*cmd, "-r", f"{fps.numerator}/{fps.denominator}", "-frames:v", str(frames), "-t", f"{seconds:.6f}", *host.h264("veryfast", 13), "-movflags", "+faststart", out], stderr=subprocess.PIPE))
        detail = done.communicate()[1].decode("utf-8", "ignore")
        stop.check()
        if done.returncode:
            raise RuntimeError(f"The clip could not be changed: {detail[-500:]}")
    finally:
        for f in (base + ".txt", base + ".wav"):
            if os.path.exists(f):
                os.remove(f)
    return {"file": name, "name": m.get("name") if m["id"] != "main" else "", "frames": frames, "width": w, "height": h, "transfer": "", "silent": not len(pcm), "photo": bool(m.get("photo")), "heard": bool(m.get("heard")),
            "made": {"of": [first, last], **how}}, (first, last)


class Moved:
    """A TimeMap of the old cut for which frames [a, b) of the reel are now frames [c, d): what stood on them goes along."""

    def __init__(self, old, a, b, c, d):
        self.old, self.fps, self.range, self.to = old, old.fps, (a, b), (c, d)

    def to_source(self, t):
        f = self.old.to_source(t) * self.fps
        (a, b), (c, d) = self.range, self.to
        return (c + (f - a) * (d - c) / (b - a)) / self.fps if a - 1e-6 <= f < b else f / self.fps

    def kept(self, start, end):
        return 1.0 if self.to[0] <= (start + end) / 2 * self.fps < self.to[1] else self.old.kept(start, end)
