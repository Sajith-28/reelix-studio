"""What an editor ran into during a day of work: undo after adding, headlines that lose words, and the tools that were missing."""

import json
import os
import subprocess

import numpy as np
import pytest

from services import inserts, pipeline, reel, rendering
from test_inserts import level
from test_reel import A, cards, film, grey, quiet, run, shades, shelf, tone  # noqa: F401  (the fixture)


def test_going_back_takes_an_added_clip_off_the_main_line(shelf, tmp_path):  # noqa: F811
    before = pipeline.view(pipeline.load(A))
    film(tmp_path / "more.mp4", [200])
    added = pipeline.add_to_line(quiet, A, [{"path": str(tmp_path / "more.mp4"), "name": "more"}], 1.0, cards(), {})
    assert added["duration"] == 5
    back = pipeline.recut(quiet, A, cards(), {"clips": before["clips"], "order": before["order"], "exact": True})
    assert back["duration"] == 4 and shades(shelf, back)[1] == [20, 60, 100, 140] and back["order"] == [[0, 120]]
    film(tmp_path / "other.mp4", [240])
    other = pipeline.add_to_line(quiet, A, [{"path": str(tmp_path / "other.mp4"), "name": "other"}], 1.0, cards(), {"clips": back["clips"], "order": back["order"]})
    assert shades(shelf, other)[1] == [20, 240, 60, 100, 140]  # the first one does not come back with it
    again = pipeline.recut(quiet, A, cards(), {"clips": added["clips"], "order": added["order"], "exact": True})
    assert shades(shelf, again)[1] == [20, 200, 60, 100, 140]  # forward again


def test_a_headline_keeps_all_its_words_when_something_is_cut(shelf):  # noqa: F811
    title = {"id": 9, "start": 0.2, "end": 3.8, "translated_text": "SUMMER CAMP 2026", "source_text": "", "line": 1, "keywords": [],
             "words": [{"word": w, "start": 0.2 + i * 1.2, "end": 1.4 + i * 1.2} for i, w in enumerate("SUMMER CAMP 2026".split())]}
    got = pipeline.recut(quiet, A, [*cards(), title], {"clips": [[30, 90, 0]]})
    mine = next(c for c in got["captions"] if c.get("line"))
    assert mine["translated_text"] == "SUMMER CAMP 2026" and len(mine["words"]) == 3 and mine["start"] == 0.2 and mine["end"] == 2.0
    assert [c["translated_text"] for c in got["captions"] if not c.get("line")] == ["one two", "seven eight"]


def size(path):
    return subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,nb_frames", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip()


def test_a_clip_can_be_faster_and_its_words_go_along(shelf):  # noqa: F811
    fast = pipeline.treat(quiet, A, 30, 90, {"speed": 2}, cards(), {"order": None})
    assert fast["duration"] == 3 and shades(shelf, fast)[1] == [20, 80, 140] or shades(shelf, fast)[1][0] == 20
    assert [(c["translated_text"], c["start"], round(c["end"], 2)) for c in fast["captions"]][1:3] == [("three four", 1.0, 1.5), ("five six", 1.5, 2.0)]
    assert [w["text"] for w in fast["transcript"] if not w["cut"]] == ["one", "two", "seven", "eight", "three", "four", "five", "six"]
    m = fast["recordings"][-1]
    assert m["made"]["of"] == [30, 90] and m["made"]["speed"] == 2 and m["frames"] == 30
    video = shelf / os.path.basename(fast["video_url"])
    assert tone(video, 1.1, 1.9, 300) > 300  # faster, but not higher
    slow = pipeline.treat(quiet, A, m["first"], m["first"] + 30, {"speed": 0.5}, fast["captions"], {"order": fast["order"], "clips": fast["clips"]})
    assert slow["duration"] == 6 and slow["recordings"][-1]["made"]["of"] == [30, 90]  # made from the original again
    k = slow["recordings"][-1]
    plain = pipeline.treat(quiet, A, k["first"], k["first"] + k["frames"], {}, slow["captions"], {"order": slow["order"], "clips": slow["clips"]})
    assert plain["duration"] == 4 and shades(shelf, plain)[1] == [20, 60, 100, 140]
    assert [(c["translated_text"], c["start"]) for c in plain["captions"]] == [("one two", 0), ("three four", 1), ("five six", 2), ("seven eight", 3)]


def test_zoom_colour_and_fades(shelf, tmp_path):  # noqa: F811
    run("-f", "lavfi", "-i", "color=c=0x404040:s=180x320:r=30:d=4,drawbox=x=90:y=0:w=90:h=320:color=0xc04040:t=fill", "-f", "lavfi", "-i", "sine=d=4", "-ac", "2", "-pix_fmt", "yuv420p", str(shelf / f"video_{A}.mp4"))

    def look(got, t):
        return np.frombuffer(run("-ss", str(t), "-i", str(shelf / os.path.basename(got["video_url"])), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"), np.uint8).reshape(320, 180, 3).astype(int)
    got = pipeline.treat(quiet, A, 30, 90, {"zoom": 2, "x": 1, "y": 0.5, "colour": "mono", "fade_in": "white", "fade_out": "black"}, [], {})
    before, start, inside, end = look(got, 0.5), look(got, 1.02), look(got, 2.0), look(got, 2.94)
    assert abs(before[160, 20, 0] - before[160, 160, 0]) > 60 and got["duration"] == 4
    assert np.ptp(inside[20:300, 20:160], axis=(0, 1)).max() < 12 and np.ptp(inside[160, 90]) < 10  # only the red half is left, without its red
    assert start[160, 90].min() > 200 and end[160, 90].max() < 40
    video = shelf / os.path.basename(got["video_url"])
    assert level(str(video), 1.6, 2.4, 440) > level(str(video), 1.0, 1.1, 440) * 1.5


def test_limits_of_what_can_be_asked():
    assert reel.wishes({"speed": 99, "zoom": 0, "colour": "x", "fade_in": "red"}) == {**reel.PLAIN, "speed": 4.0}
    assert reel.wishes({"speed": "abc", "y": float("nan")}) == reel.PLAIN and reel._tempo(4) == "atempo=2.0,atempo=2.00000" and reel._tempo(0.25) == "atempo=0.5,atempo=0.50000"


def test_music_fades_in_and_out(tmp_path, monkeypatch):
    monkeypatch.setattr(inserts, "UPLOADS", str(tmp_path))
    video, music = str(tmp_path / "v.mp4"), str(tmp_path / "m.mp3")
    run("-f", "lavfi", "-i", "color=s=64x64:d=6", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-pix_fmt", "yuv420p", video)
    run("-f", "lavfi", "-i", "sine=f=1000:d=6", "-ac", "2", music)
    got = inserts.add_sound(A, "m.mp3", music)
    inserts.mix(video, [], inserts.tracks(A, [{"sound": got["file"], "start": 0, "end": 6, "fadeIn": 2, "fadeOut": 2}], 6.0))
    a, b, c, d = (level(video, x, x + 0.3, 1000) for x in (0.1, 1.0, 3.0, 5.6))
    assert a < b < c and a < c * 0.2 and d < c * 0.25 and 0.4 * c < b < 0.75 * c


@pytest.mark.parametrize("base", [{"kinetic": True, "fontFamily": "Montserrat"}, {"fontFamily": "Montserrat"}, {"mixBlendMode": "difference", "fontFamily": "Montserrat", "color": "#ffffff"}])
def test_one_text_wears_a_style_of_its_own(tmp_path, base):
    path = str(tmp_path / "v.mp4")
    run("-f", "lavfi", "-i", "color=c=0x202020:s=270x480:r=30:d=1", "-f", "lavfi", "-i", "sine=d=1", "-pix_fmt", "yuv420p", path)
    plain = {"transition": "None", "shadowType": "none", "highlightMode": "none", "fontSize": 30, "yPercent": 76, "color": "#ffffff", **base}
    own = {"transition": "None", "shadowType": "none", "fontSize": 44, "yPercent": 25, "color": "#ff0000", "fontFamily": "Anton", "highlightMode": "box", "highlightBg": "#00ff00"}
    out = rendering.render_captioned_video(path, [{"id": 1, "start": 0, "end": 1, "translated_text": "Hello", "words": []}, {"id": 2, "start": 0, "end": 1, "translated_text": "SALE", "words": [], "line": 2, "style": own}], plain, str(tmp_path))
    f = np.frombuffer(run("-ss", "0.6", "-i", out, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"), np.uint8).reshape(480, 270, 3).astype(int)
    top, low = f[60:190], f[320:410]
    assert ((top[..., 0] > 180) & (top[..., 1] < 90)).sum() > 300 and (low.max(axis=2) > 150).sum() > 150 and not ((low[..., 0] > 180) & (low[..., 1] < 90)).any()


def test_a_cover_shows_the_finished_picture(shelf, tmp_path):  # noqa: F811
    pipeline.reopen(quiet, A)
    style = {"transition": "None", "shadowType": "none", "fontSize": 60, "yPercent": 50, "color": "#ffffff", "fontFamily": "Montserrat"}
    got = pipeline.cover(quiet, A, 2.5, str(tmp_path), [{"id": 1, "start": 2.0, "end": 3.0, "translated_text": "NOW", "source_text": "", "words": []}, {"id": 2, "start": 0, "end": 1, "translated_text": "BEFORE", "words": []}], style)
    from PIL import Image
    im = np.asarray(Image.open(tmp_path / os.path.basename(got["url"])).convert("L")).astype(int)
    assert im.shape == (320, 180) and abs(int(np.median(im)) - 100) < 12 and (im > 200).sum() > 100 and not list((shelf.parent / "TEMP").glob("cover_*"))


def test_a_deleted_project_leaves_nothing_behind(shelf):  # noqa: F811
    pipeline.recut(quiet, A, [], {"clips": [[0, 30, 0]]})
    assert list(shelf.glob(f"*{A}*"))
    pipeline.delete(A)
    assert not list(shelf.parent.rglob(f"*{A}*")) and pytest.raises(ValueError, pipeline.delete, A)


def test_a_cancelled_export_leaves_no_encoder_and_no_file(tmp_path):
    import threading
    import time

    from services import stop
    path = str(tmp_path / "v.mp4")
    run("-f", "lavfi", "-i", "testsrc=s=1080x1920:r=30:d=20", "-f", "lavfi", "-i", "sine=d=20", "-pix_fmt", "yuv420p", "-preset", "ultrafast", path)
    for style in ({}, {"mixBlendMode": "difference"}):
        flag, out, seen = stop.Flag(), tmp_path / f"out{len(style)}", []
        out.mkdir()

        def work():
            stop.use(flag)
            try:
                rendering.render_captioned_video(path, [{"id": 1, "start": 0, "end": 20, "translated_text": "Hello", "words": []}], {"fontFamily": "Montserrat", "transition": "None", **style}, str(out),
                                                 progress=lambda s, f: (seen.append(f), stop.check()))
            except stop.Stopped:
                seen.append("stopped")
        t = threading.Thread(target=work)
        t.start()
        time.sleep(1.5)
        flag.cancel()
        t.join(8)
        assert not t.is_alive() and seen[-1] == "stopped" and not list(out.glob("*.mp4")), (style, list(out.iterdir()))


def test_a_transition_changes_the_picture_and_not_the_length(shelf, tmp_path):  # noqa: F811
    base = {"clips": [[30, 60, 0]]}  # 20 | 100, 140
    hard = pipeline.recut(quiet, A, cards(), base)
    soft = pipeline.recut(quiet, A, hard["captions"], {**base, "joins": [[70, "cross", 14]]})
    a, b = (grey(shelf / os.path.basename(x["video_url"])) for x in (hard, soft))
    assert len(a) == len(b) == 90 and soft["joins"] == [[70, "cross", 14]] and [c["start"] for c in soft["captions"]] == [c["start"] for c in hard["captions"]]
    mid = b[23:37]
    assert np.abs(b[:23] - a[:23]).max() <= 3 and np.abs(b[37:] - a[37:]).max() <= 3 and (np.diff(mid) >= -2).all() and 45 < mid[7] <= 85
    made = len(list((shelf / f"pieces_{A}").glob("*.mp4")))
    for kind in reel.KINDS:
        got = pipeline.recut(quiet, A, hard["captions"], {**base, "joins": [[70, kind, 14]]})
        assert len(grey(shelf / os.path.basename(got["video_url"]))) == 90, kind
    back = pipeline.recut(quiet, A, hard["captions"], {**base, "joins": []})
    assert np.abs(grey(shelf / os.path.basename(back["video_url"])) - a).max() <= 3 and made


def test_transitions_where_there_is_nothing_left_to_show(shelf, tmp_path):  # noqa: F811
    film(tmp_path / "next.mp4", [220], size="320x180")
    got = pipeline.add_to_line(quiet, A, [{"path": str(tmp_path / "next.mp4"), "name": "next"}], None, cards(), {})
    first = got["recordings"][1]["first"]
    joined = pipeline.recut(quiet, A, cards(), {"order": got["order"], "clips": got["clips"], "joins": [[first + 5, "cross", 20], [10, "black", 20], [60, "white", 20], ["x"], [5, "nonsense", 9]]})
    g = grey(shelf / os.path.basename(joined["video_url"]))
    # two recordings side by side change over; the first clip has nothing before it, and inside one take nothing happens
    assert len(g) == 150 and joined["joins"] == [[first + 5, "cross", 20], [10, "black", 20], [60, "white", 20]] and 160 < g[120] < 205 and abs(g[60] - 100) < 4 and g[0] < 30
    p = pipeline.load(A)
    inputs, graph = reel.whole_picture(p, str(shelf), 640, (360, 640))
    run(*inputs, "-filter_complex", graph, "-map", "[cut]", str(tmp_path / "big.mp4"))
    big = grey(tmp_path / "big.mp4", 360, 640)
    assert len(big) == 150 and np.abs(big - g).max() <= 6  # the 4K export shows the same


def test_the_4k_export_shows_every_transition_where_it_belongs(shelf, tmp_path):  # noqa: F811
    base = {"clips": [[30, 45, 0], [90, 100, 0]]}
    got = pipeline.recut(quiet, A, cards(), {**base, "joins": [[60, "slide", 12], [110, "white", 8]]})
    g, p = grey(shelf / os.path.basename(got["video_url"])), pipeline.load(A)
    inputs, graph = reel.whole_picture(p, str(shelf), 640, (360, 640))
    run(*inputs, "-filter_complex", graph, "-map", "[cut]", str(tmp_path / "big.mp4"))
    big = grey(tmp_path / "big.mp4", 360, 640)
    assert len(big) == len(g) and np.abs(big - g).max() <= 6 and inputs.count("-i") == 2


def test_the_page_and_the_video_agree_on_transitions(shelf, tmp_path):  # noqa: F811
    from test_timeline_page import NODE
    film(tmp_path / "next.mp4", [220], size="320x180")
    got = pipeline.add_to_line(quiet, A, [{"path": str(tmp_path / "next.mp4"), "name": "next"}], None, cards(), {})
    first = got["recordings"][1]["first"]
    joins = [[70, "cross", 60], [first + 5, "zoom", 20], [45, "blur", 10]]
    got = pipeline.recut(quiet, A, cards(), {"order": got["order"], "clips": [*got["clips"], [30, 34, 0], [50, 60, 0]], "joins": joins})
    page = json.loads(subprocess.run([*NODE, "seams"], input=json.dumps(got), capture_output=True, text=True, check=True).stdout)
    here, at = [], 0
    for w in reel.stretches(pipeline.load(A), got["segments"]):
        if w[0] == "join":
            here.append([at + w[4] // 2, w[3], w[4]])
        at += w[4] if w[0] == "join" else w[1][1] - w[1][0]
    assert here and [[round(s["time"] * got["fps"]), s["kind"], s["frames"]] for s in page if s["kind"]] == here


def test_a_clip_keeps_its_transition_when_it_is_changed(shelf):  # noqa: F811
    base = {"clips": [[30, 60, 0]], "joins": [[70, "cross", 14]]}
    pipeline.recut(quiet, A, cards(), base)
    got = pipeline.treat(quiet, A, 60, 120, {"colour": "mono"}, cards(), {})
    p = pipeline.load(A)
    assert [w[3] for w in reel.stretches(p, got["segments"]) if w[0] == "join"] == ["cross"]
    numbers = reel._numbers(p)
    assert len(numbers) == sum(b - a for a, b in got["segments"]) and (numbers == -1).sum() == 14  # mixed pictures are never taken for a cut-out of one clip


def test_own_templates_are_kept(tmp_path, monkeypatch):
    import main
    from fastapi.testclient import TestClient
    monkeypatch.setattr(main, "TEMPLATES", str(tmp_path / "_templates.list"))
    c = TestClient(main.app)
    assert c.get("/api/templates").json() == [] and c.post("/api/templates", json={"name": " ", "style": {}}).status_code == 400
    c.post("/api/templates", json={"name": "Gold", "style": {"fontSize": 30}})
    rows = c.post("/api/templates", json={"name": "gold", "style": {"fontSize": 40}}).json()
    assert len(rows) == 1 and rows[0]["style"] == {"fontSize": 40} and c.get("/api/templates").json() == rows
    assert c.post(f"/api/templates/{rows[0]['id']}/delete").json() == []
