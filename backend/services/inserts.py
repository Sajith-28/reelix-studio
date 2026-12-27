"""
REELIX — pictures and clips the editor puts anywhere on the timeline.

A client's go into the client's library; those of an ordinary project into uploads/media_<project>/library, which is built the same
way, so finding, storing and showing them is one thing. In an ordinary project a picture is
{id, file, start, end (seconds of the edit), layout: "full" | "card", behind, cx, cy, cw (shares of the video), ar (width / height), rot, pz, px, py, c0, c1}.
frontend/src/components/PictureLayer.jsx shows the same thing in the player: change both together.
"""

import io
import os
import re
import subprocess
import tempfile

from PIL import Image, ImageDraw, ImageOps

from services import clients, host, pictures, stop
from services.audio import get_ffmpeg_bin, get_video_info

UPLOADS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "uploads")
MOVING = {".mp4", ".mov", ".webm", ".m4v"}
FADE, RISE, RISE_TIME = 0.18, 0.05, 0.3  # seconds, share of the height, seconds
CORNER = 0.03  # share of the video's width


def pack_of(job_id, client=None):
    """Where the pictures of a project are kept, in the form of a client pack."""
    if client:
        return clients.load(client)
    if not re.fullmatch(r"[0-9a-f]{12}", job_id or ""):
        raise ValueError("Unknown project.")
    return {"id": None, "path": os.path.join(UPLOADS, f"media_{job_id}")}


def facts(pack, name):
    """{"file", "video", "ratio", "seconds"} of a stored file: what the editor needs to place it."""
    path = clients.media_path(pack, name)
    if not path:
        raise ValueError("That picture is not there any more.")
    if os.path.splitext(path)[1].lower() in MOVING:
        info = get_video_info(path)
        if not info.get("duration") or not info.get("width"):
            os.remove(path)
            raise ValueError("This video could not be read. Try another file.")
        return {"file": name, "video": True, "ratio": round(info["width"] / info["height"], 4), "seconds": round(info["duration"], 2)}
    with Image.open(path) as im:
        return {"file": name, "video": False, "ratio": round(im.width / im.height, 4), "seconds": None}


def upright(name, data: bytes):
    """A photo the way it was held, small enough to work with, and as a type every part of the app can read: (name, bytes)."""
    stem, ext = os.path.splitext(name or "picture")
    if ext.lower() in MOVING:
        return name, data
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        raise ValueError("This file could not be read as a picture. Use JPG, PNG, WEBP, MP4 or MOV.") from e
    clear = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
    im = ImageOps.exif_transpose(im).convert("RGBA" if clear else "RGB")
    if clear and im.getextrema()[3][0] > 250:
        im, clear = im.convert("RGB"), False
    im.thumbnail((3000, 3000), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "PNG") if clear else im.save(out, "JPEG", quality=93)
    return stem + (".png" if clear else ".jpg"), out.getvalue()


def store(pack, name, data, topic="", credit=None):
    name, data = upright(name, data)
    return facts(pack, clients.add_media(pack, name, data, [topic] if topic else [], "card", credit))


def store_file(pack, name, path):
    """Like store(), for a file that is on the disk already: a video is moved, never read into memory."""
    if os.path.splitext(name)[1].lower() in MOVING:
        return facts(pack, clients.add_media(pack, name, None, [], "card", path=path))
    with open(path, "rb") as f:
        return store(pack, name, f.read())


def playable(pack, name):
    """The file itself when every browser can play it as it is: nothing has to be converted, however long it is."""
    path = clients.media_path(pack, name)
    if not path or os.path.splitext(path)[1].lower() not in (".mp4", ".m4v") or os.path.getsize(path) < 30_000_000:
        return None
    probe = get_ffmpeg_bin().replace("ffmpeg", "ffprobe") if os.path.sep in get_ffmpeg_bin() else "ffprobe"
    said = subprocess.run([probe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,pix_fmt,width,height", "-of", "csv=p=0", path], capture_output=True, text=True).stdout.strip().split(",")
    return path if said[:1] == ["h264"] and "yuv420p" in said and all(int(x) <= 1920 for x in said if x.isdigit()) else None


def search(words, kind):
    """Free pictures or clips to choose from: [{"thumb", "link", "credit", "kind"}]."""
    words = " ".join(re.findall(r"[^\W_]+", words or ""))[:80]
    if not words:
        return []
    if kind == "videos":
        found = [*pictures.pixabay(words, "videos", 18), *pictures.pexels(words)]
    else:
        found = pictures.pixabay(words, "photos", 24)
    return [{"thumb": o["image"], "link": o["link"], "credit": o["credit"], "kind": kind} for o in found if o.get("image")]


def fetch(pack, link, kind, topic, credit=None, small=""):
    """Downloads one search result into the project. `small`: its preview, which is still good enough when the large one is refused."""
    if kind == "videos":
        data, ext = pictures._clip(link), ".mp4"
    else:
        got = pictures._photo({"link": link}, patient=True) or (pictures._photo({"link": small}) if small else None)
        data, ext = got and got["bytes"], ".jpg"
    if not data:
        raise ValueError("This one could not be downloaded. Please choose another.")
    return store(pack, (topic or "picture") + ext, data, topic, credit)


def idea(text):
    """English words to search for, for what is being said (any language). "" when nobody could answer."""
    text = (text or "").strip()[:400]
    if not text:
        return ""
    for _, name, _ in pictures.reasons(text):
        return pictures.brief(name)[0]
    reply, _ = pictures.ask_json("A video editor wants to show one stock photo or clip while this is said in a short Instagram reel (Tamil, Tanglish or English):\n"
                                 f"{text}\nReturn only JSON: {{\"search\": \"two to four simple English words for a stock photo search\"}}", None, 8.0, True)
    return " ".join(re.findall(r"[A-Za-z0-9]+", str((reply or {}).get("search") or "")))[:60]


# ───────────────────────────── the export of an ordinary project ─────────────────────────────

def _num(v, usual, lo, hi):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return usual
    return min(hi, max(lo, v)) if v == v else usual


def usable(items, pack, duration):
    """The pictures that can be drawn, in the order they lie on each other."""
    out = []
    for e in items or []:
        path = clients.media_path(pack, e.get("file")) if isinstance(e, dict) else None
        if not path:
            continue
        a, b = _num(e.get("start"), 0.0, 0.0, duration), _num(e.get("end"), 0.0, 0.0, duration)
        if b - a >= 0.05:
            out.append({**e, "path": path, "start": a, "end": b})
    # The other video lines lie right on the main one, overlays on top of them; a lower line in the list lies above
    return sorted(out, key=lambda e: (e.get("track") != "video", e.get("layout") != "full", int(_num(e.get("line"), 0, 0, 50)), e["start"]))


def is_behind(e):
    return e.get("layout") != "full" and bool(e.get("behind"))


def box(e, W, H):
    """(width, height, middle x, middle y) in pixels."""
    if e.get("layout") == "full":
        return W, H, W / 2, H / 2
    w = _num(e.get("cw"), 0.76, 0.1, 1.5) * W
    h = w / _num(e.get("ar"), 1.5, 0.2, 5)
    return max(2, round(w / 2) * 2), max(2, round(h / 2) * 2), _num(e.get("cx"), 0.5, -0.5, 1.5) * W, _num(e.get("cy"), 0.5, -0.5, 1.5) * H


def _framing(e, iw, ih, w, h):
    """(left, top, width, height) of the part of the picture that fills w × h."""
    z, px, py = _num(e.get("pz"), 1, 1, 4), _num(e.get("px"), 0, -1, 1), _num(e.get("py"), 0, -1, 1)
    s = max(w / iw, h / ih) * z
    cw, ch = min(iw, w / s), min(ih, h / s)
    return (iw - cw) * (1 - px) / 2, (ih - ch) * (1 - py) / 2, cw, ch


def motion(e, life, full):
    """
    How an overlay comes in and goes out, as FFmpeg expressions of `t`, the seconds since its start: {fades: [(in or out, start, seconds)],
    x, y: shares of the frame, scale, turn: radians}. frontend/src/lib/inserts.js (entrance) moves it the same way on the page.
    """
    out = {"fades": [], "x": [], "y": [], "scale": [], "turn": []}
    for side in ("in", "out"):
        kind, long = e.get(f"a{side}") or "usual", min(_num(e.get(f"a{side}T"), 0.5, 0.05, 30.0), life / 2)
        if kind == "usual":
            fade = min(FADE, life / 3)
            out["fades"].append((side, 0 if side == "in" else life - fade, fade))
            if side == "in" and not full:
                out["y"].append(f"{RISE}*pow(1-clip(t/{RISE_TIME},0,1),3)")
            continue
        p = f"clip(t/{long:.4f},0,1)" if side == "in" else f"clip(({life:.4f}-t)/{long:.4f},0,1)"
        k = f"pow(1-{p},3)"
        if kind in ("fade", "pop", "zoomout", "spin"):
            fade = long if kind == "fade" else 0.35 * long
            out["fades"].append((side, 0 if side == "in" else life - fade, fade))
        if kind == "pop":
            out["scale"].append(f"max(0.02,1+2.2*pow({p}-1,3)+1.2*pow({p}-1,2))")
        elif kind == "zoomout":
            out["scale"].append(f"(1+0.9*{k})")
        elif kind == "spin":
            out["scale"].append(f"(1-0.75*{k})")
            out["turn"].append(f"-{200 * 3.14159265 / 180:.6f}*{k}")
        elif kind in ("left", "right"):
            out["x"].append(f"{'-' if kind == 'left' else ''}{k}")
        elif kind in ("up", "down"):
            out["y"].append(f"{'-' if kind == 'up' else ''}{k}")
    return {"fades": out["fades"], "x": "+".join(f"({v})" for v in out["x"]), "y": "+".join(f"({v})" for v in out["y"]), "scale": "*".join(out["scale"]), "turn": "+".join(f"({v})" for v in out["turn"])}


def scene(items, W, H, fps, tmp, matte=None):
    """
    Everything that goes between the video and its captions, for one single encoding: (inputs after the video, filter graph, name of the
    finished picture). Pictures behind the person come first, then the person again through `matte`, then the rest.
    """
    inputs, graph, last = [], [], "0:v"
    back, front = [e for e in items if matte and is_behind(e)], [e for e in items if not (matte and is_behind(e))]
    if back:
        graph.append("[0:v]split[under][clean]")
        last = "under"

    def add(*args):
        inputs.extend(args)
        return sum(1 for i in inputs if i == "-i")

    def lay(e, n):
        nonlocal last
        w, h, cx, cy = box(e, W, H)
        life, full = e["end"] - e["start"], e.get("layout") == "full"
        frames = max(1, round(life * fps))
        hold = f"loop=loop=-1:size=1:start=0,setpts=N/{fps}/TB,trim=end_frame={frames}"  # one picture, read once and shown for the whole block
        mask = Image.new("L", (w, h), 255)
        if not full:
            big = Image.new("L", (w * 2, h * 2), 0)
            ImageDraw.Draw(big).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), round(CORNER * W * 2), fill=255)
            mask = big.resize((w, h), Image.LANCZOS)
        angle = 0.0 if full else _num(e.get("rot"), 0, -360, 360) * 3.14159265 / 180
        still = os.path.join(tmp, f"{n}.png")
        if os.path.splitext(e["path"])[1].lower() in MOVING:
            from services.cutter import tone_map
            clip = get_video_info(e["path"])
            x, y, pw, ph = _framing(e, clip["width"], clip["height"], w, h)
            a = _num(e.get("c0"), 0, 0, max(0.0, clip["duration"] - 0.2)) if e.get("c1") is not None else 0.0
            b = _num(e.get("c1"), clip["duration"], a + 0.2, clip["duration"]) if e.get("c1") is not None else clip["duration"]
            piece = os.path.join(tmp, f"{n}.mp4")  # only the part that is used, so it can be repeated when the block is longer
            _run([get_ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{min(b - a, life + 0.1):.3f}", "-i", e["path"], "-an", "-vf",
                  f"crop={pw:.2f}:{ph:.2f}:{x:.2f}:{y:.2f},scale={w}:{h}:flags=lanczos{tone_map(clip.get('transfer', '')) or ':out_color_matrix=bt709:out_range=tv'},setsar=1,fps={fps},format=yuv420p",
                  "-c:v", "libx264", "-preset", "veryfast", "-crf", "13", piece])
            film = add("-stream_loop", "-1", "-t", f"{life:.3f}", "-i", piece)
            if full:
                graph.append(f"[{film}:v]format=yuva420p[p{n}]")
            else:
                mask.save(still)
                shape = add("-i", still)
                graph.append(f"[{shape}:v]format=gray,{hold}[m{n}];[{film}:v]setpts=PTS-STARTPTS[c{n}];[c{n}][m{n}]alphamerge[p{n}]")
        else:
            im = Image.open(e["path"]).convert("RGBA")
            x, y, pw, ph = _framing(e, im.width, im.height, w, h)
            im = im.resize((w, h), Image.LANCZOS, box=(x, y, x + pw, y + ph))
            if im.getextrema()[3][0] == 255:
                im.putalpha(mask)
            im.save(still)
            graph.append(f"[{add('-i', still)}:v]scale=out_color_matrix=bt709:out_range=tv,format=yuva420p,{hold}[p{n}]")
        how = motion(e, life, full)
        turn = f",rotate={angle:.6f}:c=none:ow='rotw({angle:.6f})':oh='roth({angle:.6f})'" if angle else ""
        if how["turn"]:
            turn = f",rotate='{angle:.6f}+{how['turn']}':c=none:ow='ceil(hypot(iw,ih)/2)*2':oh=ow"
        fades = "".join(f",fade=t={side}:st={at:.3f}:d={long:.3f}:alpha=1" for side, at, long in how["fades"])
        size = f",scale=w='max(2,trunc(iw*{how['scale']}/2)*2)':h='max(2,trunc(ih*{how['scale']}/2)*2)':eval=frame" if how["scale"] else ""
        graph.append(f"[p{n}]format=yuva420p{turn}{fades}{size},setpts=PTS-STARTPTS+{e['start']:.4f}/TB[q{n}]")
        begun = f"(t-{e['start']:.4f})"  # on the video's clock now
        aside, up = (f"+{share}*({re.sub(r'(?<![a-z])t(?![a-z])', begun, how[k])})" if how[k] else "" for k, share in (("x", W), ("y", H)))
        graph.append(f"[{last}][q{n}]overlay=x='{cx:.2f}-w/2{aside}':y='{cy:.2f}-h/2{up}':enable='gte(t,{e['start'] - 0.001:.4f})*lt(t,{e['end'] - 0.001:.4f})':eof_action=pass:format=yuv420[v{n}]")
        last = f"v{n}"
    for n, e in enumerate(back, 1):
        lay(e, n)
    if back:  # the person again, only while something is behind them
        when = "+".join(f"between(t,{e['start'] - 0.001:.4f},{e['end']:.4f})" for e in back)
        graph.append(f"[{add('-i', matte)}:v]scale={W}:{H}:flags=bicubic:in_range=limited:out_range=full,format=gray[cover];[clean][cover]alphamerge[person];"
                     f"[{last}][person]overlay=enable='{when}':eof_action=pass:format=yuv420[together]")
        last = "together"
    for n, e in enumerate(front, len(back) + 1):
        lay(e, n)
    return inputs, ";".join(graph), last


def draw(video, items, out_path, progress=None, crf=14, matte=None):
    """Lays the pictures over the video without captions. The sound is copied as it is."""
    info = get_video_info(video)
    with tempfile.TemporaryDirectory() as tmp:
        inputs, graph, last = scene(items, info["width"], info["height"], info["fps"], tmp, matte)
        script = os.path.join(tmp, "graph.txt")
        with open(script, "w", encoding="utf-8") as f:
            f.write(f"{graph};[{last}]format=yuv420p[out]")
        _run([*host.ffmpeg(), "-y", "-v", "error", "-progress", "pipe:1", "-nostats", *host.reading(), "-i", video, *inputs, "-/filter_complex", script, "-map", "[out]", "-map", "0:a?", "-c:a", "copy",
              *host.h264("veryfast", crf), "-t", f"{info['duration']:.4f}", "-movflags", "+faststart", out_path],
             progress and (lambda s: progress(min(1.0, s / max(0.1, info["duration"])))))
    return out_path


def _run(cmd, seconds=None):
    with tempfile.TemporaryFile() as err:
        proc = stop.watch(subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True))
        for line in proc.stdout:
            if seconds and line.startswith("out_time_us=") and line[12:].strip().isdigit():
                seconds(int(line[12:]) / 1e6)
        code = proc.wait()
        stop.check()
        if code:
            err.seek(0)
            raise RuntimeError(f"A picture could not be placed: {err.read().decode('utf-8', 'ignore')[-400:]}")


def carry(items, old, new):
    """The pictures of an ordinary project moved to a new cut; those whose place was cut away disappear."""
    out = []
    for e in items or []:
        s, last = old.to_source(float(e["start"])), old.to_source(max(float(e["start"]), float(e["end"]) - 1e-3))
        a, b = round(new.to_edit(s), 3), round(new.until(s, last), 3)
        if b - a >= 0.2:
            out.append({**e, "start": a, "end": b})
    return out


# ───────────────────────────── sound ─────────────────────────────

HEARD = {".mp3", ".m4a", ".wav", ".aac", ".ogg", ".opus", ".flac", ".mp4", ".mov", ".m4v", ".webm", ".amr", ".3gp"}


def sound_folder(job_id):
    return os.path.join(pack_of(job_id)["path"], "sound")


def sound_path(job_id, name):
    path = os.path.join(sound_folder(job_id), os.path.basename(name or ""))
    return path if name and os.path.isfile(path) else None


def add_sound(job_id, name, path):
    """
    Keeps the sound of a file (music, a voice note, or a video) in a form every browser plays.
    Returns {"file", "url", "seconds", "peaks"} or None when nothing can be heard in it.
    """
    from services import cutter
    stem, ext = os.path.splitext(os.path.basename(name or "sound"))
    if ext.lower() not in HEARD:
        raise ValueError(f"{ext or 'This file type'} is not supported. Use MP3, M4A, WAV, OGG or a video.")
    stem = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")[:40] or "sound"
    folder = sound_folder(job_id)
    os.makedirs(folder, exist_ok=True)
    n, out = 2, os.path.join(folder, stem + ".m4a")
    while os.path.exists(out):
        out, n = os.path.join(folder, f"{stem}-{n}.m4a"), n + 1
    part = out + ".part.m4a"
    done = stop.watch(subprocess.Popen([get_ffmpeg_bin(), "-y", "-v", "error", "-i", path, "-map", "0:a:0", "-vn", "-ac", "2", "-ar", str(cutter.RATE), "-c:a", "aac", "-b:a", "192k",
                                        "-movflags", "+faststart", part], stderr=subprocess.DEVNULL)).wait()
    stop.check()
    if done or not os.path.isfile(part) or os.path.getsize(part) < 500:
        if os.path.exists(part):
            os.remove(part)
        return None
    os.replace(part, out)
    pcm = cutter._pcm(out)
    if not len(pcm):
        os.remove(out)
        return None
    return {"file": os.path.basename(out), "url": f"/uploads/media_{job_id}/sound/{os.path.basename(out)}", "seconds": round(len(pcm) / cutter.RATE, 2),
            "peaks": cutter.peaks(pcm, int(min(1500, max(60, len(pcm) / cutter.RATE * 12))))}


def with_sound(job_id, pack, got):
    """A stored clip with the sound that belongs to it, when it has any."""
    if got.get("video"):
        sound = add_sound(job_id, got["file"], clients.media_path(pack, got["file"]))
        if sound:
            got = {**got, "sound": sound["file"], "sound_url": sound["url"], "peaks": sound["peaks"]}
    return got


def tracks(job_id, items, duration):
    """The added sounds that can be heard: [{"path", "start", "end", "from", "volume"}]."""
    out = []
    for e in items or []:
        path = sound_path(job_id, e.get("sound")) if isinstance(e, dict) else None
        if not path:
            continue
        a, b = _num(e.get("start"), 0.0, 0.0, duration), _num(e.get("end"), 0.0, 0.0, duration)
        volume = _num(e.get("vol"), 1.0, 0.0, 1.0)
        if b - a >= 0.05 and volume > 0.004:
            out.append({"path": path, "start": a, "end": b, "from": _num(e.get("from"), 0.0, 0.0, 36000.0), "volume": volume,
                        "in": _num(e.get("fadeIn"), 0.0, 0.0, 10.0), "out": _num(e.get("fadeOut"), 0.0, 0.0, 10.0)})
    return out


def mix(video, main, added, out_path=None):
    """
    The sound of a finished video: its own with the loudness in `main` (lanes.sound_filter), and `added` on top of it.
    The picture is copied as it is.
    """
    from services import lanes
    if not added:
        return lanes.set_sound(video, main, get_video_info(video)["duration"])
    duration = get_video_info(video)["duration"]
    inputs, graph, names = ["-i", video], [], ["[a0]"]
    own = lanes.sound_filter(main, duration)
    graph.append(f"[0:a:0]{own + ',' if own else ''}aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,apad=whole_dur={duration:.4f}[a0]")
    for n, t in enumerate(added, 1):
        life = t["end"] - t["start"]
        come, go = (max(min(0.03, life / 4), min(t.get(k) or 0.0, life / 2)) for k in ("in", "out"))
        inputs += ["-ss", f"{t['from']:.3f}", "-t", f"{life:.3f}", "-i", t["path"]]
        graph.append(f"[{n}:a:0]aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo,asetpts=PTS-STARTPTS,volume={t['volume']:.3f},"
                     f"afade=t=in:st=0:d={come:.3f},afade=t=out:st={max(0.0, life - go):.3f}:d={go:.3f},adelay={round(t['start'] * 1000)}:all=1[a{n}]")
        names.append(f"[a{n}]")
    graph.append(f"{''.join(names)}amix=inputs={len(names)}:duration=first:normalize=0,alimiter=limit=0.97:level=0[out]")
    out = f"{video}.sound.mp4"
    try:
        _run([get_ffmpeg_bin(), "-y", "-v", "error", *inputs, "-filter_complex", ";".join(graph), "-map", "0:v:0", "-map", "[out]", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
              "-t", f"{duration:.4f}", "-movflags", "+faststart", out])
        os.replace(out, out_path or video)
    finally:
        if os.path.exists(out):
            os.remove(out)
    return out_path or video


def carry_sound(items, old, new):
    """Added sounds on a new cut: each keeps its length and starts at the same moment of the video as before."""
    out = []
    for e in items or []:
        a = round(new.to_edit(old.to_source(float(e["start"]))), 3)
        b = round(min(new.duration, a + float(e["end"]) - float(e["start"])), 3)
        if b - a >= 0.1:
            out.append({**e, "start": a, "end": b})
    return out
