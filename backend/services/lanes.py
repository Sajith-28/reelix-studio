"""
REELIX — what the editor changes by hand on the timeline: clips cut away or brought back, sound levels and text lines.

`clips` and `sound` are lists of [first frame, last frame (exclusive), value] in frames of the ORIGINAL recording, so they survive every
new cut. A clip's value is 1 (stays) or 0 (goes) and beats all automatic decisions; a sound's value is its loudness, 0 to 1.
frontend/src/lib/timeline.js works with the same lists: change both together.
"""

import os
import subprocess

STEP_LOW, STEP_HIGH = 12.0, 24.0  # percent of the height between two text lines


def tidy(ranges, total, top=1.0):
    """The usable ranges of a list from the browser: whole frames inside the recording, in order, none on top of another."""
    out = []
    for r in ranges or []:
        try:
            a, b, v = max(0, int(r[0])), min(total, int(r[1])), float(r[2])
        except (TypeError, ValueError, IndexError):
            continue
        if b > a and v == v:
            out = paint(out, a, b, min(top, max(0.0, v)))
    return out


def paint(ranges, a, b, value=None):
    """The list with [a, b) set to `value`; None takes the range out of the list."""
    out = []
    for x, y, v in ranges:
        if x < min(y, a):
            out.append([x, min(y, a), v])
        if max(x, b) < y:
            out.append([max(x, b), y, v])
    if value is not None:
        out.append([a, b, value])
    out.sort(key=lambda r: r[0])
    joined = []
    for r in out:
        if joined and joined[-1][1] == r[0] and joined[-1][2] == r[2]:
            joined[-1][1] = r[1]
        else:
            joined.append(list(r))
    return joined


def number(v, usual=0.0):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return usual
    return v if v == v else usual


def lifted(style, line):
    """The style for a caption on text line `line` (0 is the first): every line stands one step higher, or lower when the text is near the top."""
    n = int(number(line))
    if n <= 0:
        return style
    position = style.get("position", "bottom")
    y = number(style.get("yPercent"), 15 if position == "top" else 50 if position == "center" else 82)
    step = min(STEP_HIGH, max(STEP_LOW, number(style.get("fontSize"), 28) * number(style.get("lineHeight"), 1.05) * 2 / 5.2 + 3))
    return {**style, "yPercent": round(min(95.0, max(5.0, y + (-step if y >= 40 else step) * n)), 2)}


def by_line(captions, style):
    """[(style, captions)]: the captions of every text line, a step higher each, and every text that has a style and a place of its own."""
    lines, own = {}, []
    for c in captions:
        if isinstance(c.get("style"), dict):
            own.append((c["style"], [c]))
        else:
            lines.setdefault(max(0, int(number(c.get("line")))), []).append(c)
    return [*((lifted(style, n), cards) for n, cards in sorted(lines.items())), *own]


# ───────────────────────────── sound ─────────────────────────────

RAMP = 0.012  # seconds: a sound that starts or stops at once clicks


def sound_filter(ranges, duration):
    """The audio filter for [[start, end, loudness]] in seconds of the edit, or "" when nothing changes."""
    clean = []
    for r in ranges or []:
        try:
            a, b, v = max(0.0, float(r[0])), min(duration, float(r[1])), min(1.0, max(0.0, float(r[2])))
        except (TypeError, ValueError, IndexError):
            continue
        if b - a > 0.001 and v < 0.999:
            clean.append([a, b, v])
    clean.sort()
    joined = []
    for r in clean:
        if joined and r[0] - joined[-1][1] < 0.002 and joined[-1][2] == r[2]:
            joined[-1][1] = r[1]
        else:
            joined.append(r)
    if not joined:
        return ""
    terms = []
    for a, b, v in joined:
        a, b = (-1.0 if a < 0.002 else a), (duration + 60 if b > duration - 0.002 else b)
        terms.append(f"{v - 1:.4f}*clip((t-{a:.4f})/{RAMP}+0.5,0,1)*clip(({b:.4f}-t)/{RAMP}+0.5,0,1)")
    level = "(1" + "".join(terms) + ")"
    return f"aformat=channel_layouts=stereo,aeval=exprs='val(0)*{level}|val(1)*{level}':channel_layout=stereo,aformat=sample_fmts=fltp:channel_layouts=stereo"


def set_sound(path, ranges, duration):
    """Changes the loudness of a finished video in place; the picture is copied as it is."""
    from services.stop import watch
    from services.audio import get_ffmpeg_bin
    af = sound_filter(ranges, duration)
    if not af:
        return path
    out = f"{path}.sound.mp4"
    try:
        proc = watch(subprocess.Popen([get_ffmpeg_bin(), "-y", "-v", "error", "-i", path, "-map", "0:v:0", "-map", "0:a:0?", "-c:v", "copy",
                                       "-af", af, "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", out], stderr=subprocess.PIPE))
        detail = proc.communicate()[1].decode("utf-8", "ignore")
        if proc.returncode:
            raise RuntimeError(f"The sound could not be changed: {detail[-400:]}")
        os.replace(out, path)
    finally:
        if os.path.exists(out):
            os.remove(out)
    return path


# ───────────────────────────── titles with times of their own ─────────────────────────────

def carry_times(plan, options, old, new):
    """Titles with a time of their own, moved from the old edited timeline to the new one. Zooms are kept by their place in the recording and stay."""
    def there(t):
        return round(new.to_edit(old.to_source(float(t))), 3)

    moved = []
    for e in plan or []:
        e = dict(e)
        a, b = e.get("t0"), e.get("t1")
        if a is not None:
            e["t0"] = there(a)
        if b is not None:
            e["t1"] = there(max(0.0, float(b) - 1e-3))
        if a is not None and b is not None and e["t1"] - e["t0"] < 0.2:  # what it stood on was cut away: its words decide again
            for k in ("t0", "t1", "moved"):
                e.pop(k, None)
        moved.append(e)
    return moved, dict(options or {})
