"""What an editor ran into during a day of work: undo after adding, headlines that lose words, and the tools that were missing."""

import os
import subprocess

import numpy as np
import pytest

from services import inserts, pipeline, reel, rendering
from test_inserts import level
from test_reel import A, cards, film, quiet, run, shades, shelf, tone  # noqa: F401  (the fixture)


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
