"""Film burn and its family, how clips and overlays come in and go out, and that the page moves overlays like the export."""

import json
import os
import subprocess

import numpy as np
import pytest

from services import effects, inserts, pipeline, reel
from test_reel import A, cards, film, grey, quiet, run, shades, shelf, tone  # noqa: F401  (the fixture)
from test_timeline_page import NODE

BASE = {"clips": [[30, 60, 0]]}  # shades 20 | 100, 140


def picture(value, w=108, h=192):
    return np.full((h, w, 3), value, np.uint8)


@pytest.mark.parametrize("kind", effects.JOINS)
def test_a_transition_starts_with_one_picture_and_ends_with_the_other(kind):
    a, b, n = picture(60), picture(170), 24
    frames = [effects.join(kind, a, b, i, n) for i in range(n)]
    assert all(f.shape == a.shape and f.dtype == np.uint8 for f in frames)
    assert abs(frames[0].mean() - 60) < 14 and abs(frames[-1].mean() - 170) < 14
    assert np.array_equal(effects.join(kind, a, b, 9, n), frames[9])  # the same every time, or the preview would not match the export
    if kind in ("burn", "gold", "glare"):
        assert max(f.mean() for f in frames) > 215


@pytest.mark.parametrize("kind", effects.MOVES)
def test_an_animation_ends_with_the_picture_as_it_is(kind):
    rng = np.random.default_rng(1)
    img = np.repeat(np.repeat(rng.integers(30, 220, (24, 14, 3), np.uint8), 8, 0), 8, 1)
    come, go = ([effects.move(kind, img, i, 20, out=out) for i in range(20)] for out in (False, True))
    near, far = (np.abs(f.astype(int) - img).mean() for f in (come[-1], come[0]))
    assert near < 9 and far > near + 3
    assert np.abs(go[0].astype(int) - img).mean() < 9 and np.abs(go[-1].astype(int) - img).mean() > 6


def test_animations_take_the_time_they_are_given(shelf):  # noqa: F811
    plain = pipeline.recut(quiet, A, cards(), BASE)
    got = pipeline.recut(quiet, A, plain["captions"], {**BASE, "moves": [[62, "in", "fade", 20], [118, "out", "fade", 12]]})
    a, b = (grey(shelf / os.path.basename(x["video_url"])) for x in (plain, got))
    assert len(a) == len(b) and got["moves"] == [[62, "in", "fade", 20], [118, "out", "fade", 12]] and got["duration"] == plain["duration"]
    changed = np.flatnonzero(np.abs(a - b) > 5)
    assert changed[0] == 30 and changed[changed < 60][-1] in range(44, 50) and b[30] < 12 and (np.diff(b[30:50]) >= -2).all()
    assert (np.diff(b[78:90]) <= 2).all() and b[89] < 12
    again = pipeline.recut(quiet, A, plain["captions"], {**BASE, "moves": []})
    assert np.abs(grey(shelf / os.path.basename(again["video_url"])) - a).max() <= 3


def test_a_burn_at_a_split_of_one_take(shelf):  # noqa: F811
    got = pipeline.recut(quiet, A, cards(), {"splits": [90], "joins": [[92, "burn", 16]], "moves": [[92, "in", "fade", 10], [5, "in", "gold", 8]]})
    p = pipeline.load(A)
    assert [w[0] for w in reel.stretches(p, got["segments"])] == ["move", "clip", "join", "clip"]  # the transition stands in for the animation there
    g = grey(shelf / os.path.basename(got["video_url"]))
    assert len(g) == 120 and g[88:92].max() > 200 and abs(g[60] - 100) < 4 and got["splits"] == [90]
    inputs, graph = reel.whole_picture(p, str(shelf), 640, (360, 640))
    big = shelf / "big.mp4"
    run(*inputs, "-filter_complex", graph, "-map", "[cut]", str(big))
    big = grey(big, 360, 640)
    assert len(big) == 120 and np.abs(big[:80] - g[:80]).max() <= 12


def test_two_long_animations_share_a_short_clip(shelf):  # noqa: F811
    got = pipeline.recut(quiet, A, cards(), {**BASE, "moves": [[62, "in", "blur", 60], [118, "out", "blur", 60]]})
    parts = reel.stretches(pipeline.load(A), got["segments"])
    assert [w[4] for w in parts if w[0] == "move"] == [30, 30] and sum(w[4] if w[0] != "clip" else w[1][1] - w[1][0] for w in parts) == 90


def test_the_page_counts_like_the_video(shelf):  # noqa: F811
    edits = {**BASE, "splits": [12, 80], "joins": [[14, "leak", 40], [62, "whip", 9], [82, "burn", 200]]}
    got = pipeline.recut(quiet, A, cards(), edits)
    page = json.loads(subprocess.run([*NODE, "seams"], input=json.dumps(got), capture_output=True, text=True, check=True).stdout)
    here, at = [], 0
    for w in reel.stretches(pipeline.load(A), got["segments"]):
        if w[0] == "join":
            here.append([at + w[4] // 2, w[3], w[4]])
        at += w[1][1] - w[1][0] if w[0] == "clip" else w[4]
    assert len(here) == 3 and [[round(s["time"] * got["fps"]), s["kind"], s["frames"]] for s in page if s["kind"]] == here


KINDS = ("usual", "none", "fade", "pop", "zoomout", "spin", "left", "right", "up", "down")


def _worth(text, t):
    import math
    return eval(text or "0", {"__builtins__": {}}, {"t": t, "pow": pow, "max": max, "clip": lambda v, a, b: min(b, max(a, v)), "math": math})  # noqa: S307  (our own expression)


def test_overlays_move_the_same_on_the_page_and_in_the_export():
    asks = [{"ain": a, "ainT": 0.6, "aout": b, "aoutT": 0.9, "full": full, "t": t} for a, b in zip(KINDS, KINDS[3:] + KINDS[:3]) for full in (False, True) for t in (0.0, 0.05, 0.2, 0.45, 1.5, 2.3, 2.7, 2.95)]
    page = json.loads(subprocess.run([*NODE, "entrance"], input=json.dumps(asks), capture_output=True, text=True, check=True).stdout)
    for e, got in zip(asks, page):
        m, t = inserts.motion(e, 3.0, e["full"]), e["t"]
        seen = min([1.0, *(min(1, max(0, (t - at) / long if side == "in" else (at + long - t) / long)) for side, at, long in m["fades"])])
        here = [seen, _worth(m["x"], t), _worth(m["y"], t), _worth(m["scale"] or "1", t), _worth(m["turn"], t) * 180 / 3.14159265]
        assert here == pytest.approx([got["opacity"], got["dx"], got["rise"], got["scale"], got["turn"]], abs=2e-3), e


def test_an_overlay_flies_in_and_shrinks_away_in_the_export(tmp_path, monkeypatch):
    from PIL import Image
    film(tmp_path / "v.mp4", [0, 0], size="180x320")
    Image.new("RGB", (200, 200), (255, 255, 255)).save(tmp_path / "p.jpg")
    e = {"path": str(tmp_path / "p.jpg"), "file": "p.jpg", "start": 0.0, "end": 2.0, "layout": "card", "cw": 0.5, "ar": 1.0, "cx": 0.5, "cy": 0.5, "ain": "left", "ainT": 0.8, "aout": "pop", "aoutT": 0.6}
    inserts.draw(str(tmp_path / "v.mp4"), [e], str(tmp_path / "o.mp4"))
    raw = subprocess.run([*effects_ffmpeg(), "-v", "error", "-i", str(tmp_path / "o.mp4"), "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 320, 180) > 128
    middle = [np.nonzero(x.any(0))[0].mean() if x.any() else -90 for x in f]
    area = [x.sum() for x in f]
    assert middle[3] < 60 < middle[15] <= middle[25] + 1 and abs(middle[28] - 90) < 3
    assert area[35] == pytest.approx(90 * 90, rel=0.06) and area[57] < 0.5 * area[35] and max(area[42:55]) > 1.01 * area[35]  # a small swing before it goes


def effects_ffmpeg():
    from services.audio import get_ffmpeg_bin
    return [get_ffmpeg_bin()]
