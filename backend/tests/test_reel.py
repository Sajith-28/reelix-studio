"""The main line: several recordings, clips in any order, and a cut that is put together from pieces."""

import os
import subprocess
from fractions import Fraction

import numpy as np
import pytest

from services import captions as cap, cutter, pipeline, reel, roughcut

A = "aaaaaaaaaaaa"
quiet = lambda s, f: None  # noqa: E731


def run(*args):
    return subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True, capture_output=True).stdout


def test_an_order_always_holds_every_frame_once():
    assert reel.blocks(None, 100) == [[0, 100]] and reel.blocks([[40, 100], [0, 40]], 100) == [[40, 100], [0, 40]]
    assert reel.blocks([[50, 70], [60, 80], ["x"], [90, 500]], 100) == [[50, 80], [90, 100], [0, 50], [80, 90]]
    for order in (None, [[50, 70], [60, 80], [90, 500]], [[3, 3], [99, 0]]):
        got = reel.blocks(order, 100)
        assert sorted(f for a, b in got for f in range(a, b)) == list(range(100))


def test_a_block_is_put_before_a_frame_or_at_the_end():
    assert reel.place(None, 100, 60, 80, before=20) == [[0, 20], [60, 80], [20, 60], [80, 100]]
    assert reel.place(None, 100, 0, 20) == [[20, 100], [0, 20]]
    assert reel.place([[0, 20], [60, 80], [20, 60], [80, 100]], 100, 60, 80, after=59) == [[0, 100]]


def test_what_is_kept_is_played_in_the_order():
    keep = np.ones(100, bool)
    keep[30:40] = False
    assert reel.in_order(keep, None) == [(0, 30), (40, 100)]
    assert reel.in_order(keep, [[50, 100], [0, 50]]) == [(50, 100), (0, 30), (40, 50)]


def test_times_in_another_order():
    t = roughcut.TimeMap([(50, 100), (0, 30), (40, 50)], 10)
    assert t.to_edit(5) == 0 and t.to_edit(0) == 5 and t.to_edit(3.5) == 8 and t.to_source(0) == 5 and t.to_source(8.5) == 4.5 and t.duration == 9
    assert t.until(4.5, 5.5) == 9.0  # frame 50 is played at the very beginning: a word does not reach there
    assert t.until(2.5, 4.5) == 8.5 and t.until(6, 7) == 2
    old = roughcut.TimeMap([(0, 30), (40, 100)], 10)
    assert [old.to_edit(x) for x in (0, 2.9, 3.0, 3.5, 4.0, 9.9, 10, 12)] == [0, 2.9, 3.0, 3.0, 3.0, 8.9, 9, 9]


def test_a_caption_whose_words_are_parted_becomes_two():
    words = [{"word": w, "start": i, "end": i + 0.8} for i, w in enumerate("one two three four".split())]
    card = {"id": 1, "start": 0, "end": 3.8, "translated_text": "one two three four", "words": words, "keywords": []}
    old, new = roughcut.TimeMap([(0, 40)], 10), roughcut.TimeMap([(20, 40), (0, 20)], 10)
    out = cap.finish(cap.carry_over([card], old, new), new.duration)
    assert [(c["translated_text"], c["start"], c["end"]) for c in out] == [("three four", 0, 2.0), ("one two", 2.0, 4.0)]


# ───────────── real videos: every second of a recording has a brightness of its own ─────────────

def film(path, levels, size="180x320", tone=300, sound=True):
    parts = "".join(f"color=c=0x{v:02x}{v:02x}{v:02x}:s={size}:r=30:d=1[c{i}];" for i, v in enumerate(levels)) + "".join(f"[c{i}]" for i in range(len(levels))) + f"concat=n={len(levels)}[v]"
    run("-filter_complex", parts, *(["-f", "lavfi", "-i", f"sine=f={tone}:d={len(levels)}"] if sound else []), "-map", "[v]", *(["-map", "0:a", "-ac", "2"] if sound else []), "-pix_fmt", "yuv420p", str(path))


def grey(path, w=180, h=320):
    """Brightness in the middle of every frame."""
    raw = np.frombuffer(run("-i", str(path), "-f", "rawvideo", "-pix_fmt", "gray", "-"), np.uint8).reshape(-1, h, w)
    return raw[:, h // 2, w // 2].astype(int)


def tone(path, a, b, hz):
    x = np.frombuffer(run("-ss", str(a), "-t", str(b - a), "-i", str(path), "-map", "0:a", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"), np.int16).astype(float)
    f = np.abs(np.fft.rfft(x)) / len(x)
    k = round(hz * len(x) / 16000)
    return float(f[max(0, k - 5):k + 6].max())


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    for name in ("UPLOADS", "PROJECTS", "TEMP"):
        (tmp_path / name).mkdir()
        monkeypatch.setattr(pipeline, name, str(tmp_path / name))
    monkeypatch.setattr(pipeline.inserts, "UPLOADS", str(tmp_path / "UPLOADS"))
    film(tmp_path / "UPLOADS" / f"video_{A}.mp4", [20, 60, 100, 140])
    words = [{"text": t, "say": t, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, t in enumerate("one two three four five six seven eight".split())]
    pipeline.save({"job_id": A, "source": f"video_{A}.mp4", "cut": f"cut_{A}_1.mp4", "revision": 1, "filename": "IMG_1.MOV", "language": "en", "target": "English", "engine": "x", "ai_engine": None,
                   "width": 180, "height": 320, "transfer": "", "client": None, "has_audio": True, "fps": [30, 1], "total_frames": 120, "words": words, "mistakes": [], "db": [-20.0] * 200,
                   "settings": roughcut.settings_with_defaults({}), "overrides": {}, "cuts": [], "captions": [], "segments": [[0, 120]]})
    monkeypatch.setattr(cap, "_asked", lambda words: None)
    return tmp_path / "UPLOADS"


def cards():
    w = [{"word": t, "start": i * 0.5, "end": i * 0.5 + 0.4, "wid": i} for i, t in enumerate("one two three four five six seven eight".split())]
    return [{"id": k + 1, "start": k * 1.0, "end": k + 0.9, "translated_text": f"{a['word']} {b['word']}", "keywords": [], "words": [a, b]} for k, (a, b) in enumerate(zip(w[::2], w[1::2]))]


def shades(folder, got):
    g = grey(folder / os.path.basename(got["video_url"]))
    return len(g), [int(round(g[i] / 20) * 20) for i in range(15, len(g), 30)]


def test_clips_change_places_and_everything_goes_along(shelf):
    got = pipeline.recut(quiet, A, cards(), {"order": [[60, 90], [0, 60], [90, 120]]})
    assert shades(shelf, got) == (120, [100, 20, 60, 140]) and got["segments"] == [(60, 90), (0, 60), (90, 120)] and got["duration"] == 4
    assert [(c["translated_text"], c["start"]) for c in got["captions"]] == [("five six", 0), ("one two", 1), ("three four", 2), ("seven eight", 3)]
    made = set(os.listdir(shelf / f"pieces_{A}"))
    again = pipeline.recut(quiet, A, got["captions"], {"order": [[60, 90], [0, 60], [90, 120]], "clips": [[0, 30, 0]]})
    assert shades(shelf, again) == (90, [100, 60, 140]) and len(set(os.listdir(shelf / f"pieces_{A}")) - made) == 1  # only the shortened clip was encoded
    back = pipeline.recut(quiet, A, cards(), {"order": [], "clips": [], "exact": True})
    assert shades(shelf, back) == (120, [20, 60, 100, 140]) and [c["start"] for c in back["captions"]] == [0, 1, 2, 3]


def test_a_video_and_a_photo_go_on_the_main_line(shelf, tmp_path):
    film(tmp_path / "wide.mp4", [200, 240], size="320x180", tone=2000)
    from PIL import Image
    Image.new("RGB", (400, 300), (80, 80, 80)).save(tmp_path / "shop.jpg")
    got = pipeline.add_to_line(quiet, A, [{"path": str(tmp_path / "wide.mp4"), "name": "wide"}, {"path": str(tmp_path / "shop.jpg"), "name": "shop"}], 1.0, cards(), {})
    assert got["duration"] == 9 and shades(shelf, got) == (270, [20, 200, 240, 80, 80, 80, 60, 100, 140])
    assert [(m["name"], m["heard"], m["photo"]) for m in got["recordings"]] == [("IMG_1.MOV", True, None), ("wide", False, False), ("shop", True, True)]
    assert [(c["translated_text"], c["start"]) for c in got["captions"]] == [("one two", 0), ("three four", 6), ("five six", 7), ("seven eight", 8)]
    video = shelf / os.path.basename(got["video_url"])
    assert tone(video, 1.2, 2.8, 2000) > 500 > 20 > tone(video, 3.3, 5.7, 2000) and tone(video, 0.2, 0.8, 300) > 500
    p = pipeline.load(A)
    assert not (tmp_path / "wide.mp4").exists() and pipeline._detect(p) is None and p["total_frames"] == 120  # rough cut looks at the first recording only
    end = pipeline.add_to_line(quiet, A, [{"path": str(shelf / p["added"][0]["file"]), "name": "again", "copy": True}], None, got["captions"], {"order": got["order"], "clips": got["clips"]})
    assert end["duration"] == 11 and shades(shelf, end)[1][-3:] == [140, 200, 240] and (shelf / p["added"][0]["file"]).exists()
    xml = pipeline.premiere(A, "x")
    assert xml.count("<pathurl>") == 4 and xml.count('<clipitem id="v') == 5


def test_captions_for_a_clip_that_was_added(shelf, tmp_path, monkeypatch):
    film(tmp_path / "talk.mp4", [200, 240])
    got = pipeline.add_to_line(quiet, A, [{"path": str(tmp_path / "talk.mp4"), "name": "talk"}], 2.0, cards(), {})
    asked = []
    monkeypatch.setattr(pipeline.asr, "transcribe", lambda wav, spoken: asked.append(1) or {"language": "en", "words": [{"text": "Hello", "start": 0.1, "end": 0.6}, {"text": "friends", "start": 0.7, "end": 1.4}], "notes": [], "engine": "x"})
    monkeypatch.setattr(pipeline, "ask_json", lambda *a, **k: (None, "off"))
    first, last = got["recordings"][1]["first"], got["recordings"][1]["first"] + 60
    out = pipeline.clip_captions(quiet, A, first, last, got["captions"])
    assert [(c["translated_text"], round(c["start"], 1)) for c in out["captions"]] == [("one two", 0), ("three four", 1), ("Hello friends", 2.1), ("five six", 4), ("seven eight", 5)]
    assert out["recordings"][1]["heard"] and [w["text"] for w in out["transcript"] if w["added"]] == ["Hello", "friends"]
    twice = pipeline.clip_captions(quiet, A, first, last, out["captions"])
    assert len(asked) == 1 and len(twice["captions"]) == 5  # listened to once, and nothing is there double
    own = pipeline.clip_captions(quiet, A, 0, 60, [])  # also for the first recording, whose words are known
    assert " ".join(c["translated_text"] for c in own["new"]) == "one two three four"
    cut = pipeline.recut(quiet, A, out["captions"], {"overrides": {"8": "cut"}, "order": got["order"]})
    assert "Hello" not in " ".join(c["translated_text"] for c in cut["captions"]) and cut["duration"] < 6


def test_a_silent_clip_says_so(shelf, tmp_path):
    film(tmp_path / "mute.mp4", [200], sound=False)
    got = pipeline.add_to_line(quiet, A, [{"path": str(tmp_path / "mute.mp4"), "name": "mute"}], None, [], {})
    m = got["recordings"][1]
    assert m["silent"] and got["duration"] == 5 and tone(shelf / os.path.basename(got["video_url"]), 4.1, 4.9, 300) < 5
    with pytest.raises(ValueError, match="no sound"):
        pipeline.clip_captions(quiet, A, m["first"], m["first"] + 30, [])
    with pytest.raises(ValueError, match="could not be read"):
        (tmp_path / "bad.mp4").write_bytes(b"nothing")
        pipeline.add_to_line(quiet, A, [{"path": str(tmp_path / "bad.mp4"), "name": "bad"}], None, [], {})
    assert len(pipeline.load(A)["added"]) == 1


def test_the_4k_export_reads_all_recordings_in_their_order(shelf, tmp_path):
    film(tmp_path / "wide.mp4", [200], size="320x180")
    pipeline.add_to_line(quiet, A, [{"path": str(tmp_path / "wide.mp4"), "name": "wide"}], 1.0, [], {})
    p = pipeline.load(A)
    inputs, graph = reel.whole_picture(p, str(shelf), 640, (360, 640))
    out = tmp_path / "big.mp4"
    run(*inputs, "-filter_complex", graph, "-map", "[cut]", str(out))
    g = grey(out, 360, 640)
    assert len(g) == 150 and [int(round(g[i] / 20) * 20) for i in range(15, 150, 30)] == [20, 200, 60, 100, 140]


def test_pieces_have_the_right_frames_at_every_rate(tmp_path):
    """A cut in an odd frame rate, with trims in the middle of a second, frame by frame."""
    src = tmp_path / "v.mp4"
    run("-f", "lavfi", "-i", "color=c=black:s=64x64:r=30000/1001:d=12,geq=lum='mod(N,200)':cb=128:cr=128", "-f", "lavfi", "-i", "sine=d=12", "-pix_fmt", "yuv420p", "-qp", "0", str(src))
    p = {"job_id": A, "source": "v.mp4", "fps": [30000, 1001], "total_frames": 350, "width": 64, "height": 64, "transfer": "", "has_audio": True, "segments": [(170, 331), (3, 7), (40, 160)]}
    reel.render(p, str(tmp_path), str(tmp_path / "out.mp4"))
    raw = np.frombuffer(run("-i", str(tmp_path / "out.mp4"), "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"), np.uint8).reshape(-1, 64 * 96)
    want = [f % 200 for a, b in p["segments"] for f in range(a, b)]
    assert len(raw) == len(want) and np.abs(raw[:, 2000].astype(int) - want).max() <= 2
    for spans in ([(251, 260)], [(5, 9), (300, 349)], [(149, 152)]):  # read from the middle of the recording: still the right frames
        q = {**p, "segments": spans, "job_id": "b" * 12}
        reel.render(q, str(tmp_path), str(tmp_path / "part.mp4"))
        raw = np.frombuffer(run("-i", str(tmp_path / "part.mp4"), "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"), np.uint8).reshape(-1, 64 * 96)
        want = [f % 200 for a, b in spans for f in range(a, b)]
        assert len(raw) == len(want) and np.abs(raw[:, 2000].astype(int) - want).max() <= 2, spans
    assert reel.fps_of(p) == Fraction(30000, 1001) and len(p["pieces"][0]) == 5 and cutter.RATE == 48000


def test_a_clip_is_lifted_onto_a_line_of_its_own_and_put_back(shelf, tmp_path):
    pipeline.reopen(quiet, A)  # makes the cut
    got = pipeline.lift(quiet, A, "", 60, 90, "Clip")
    assert got["video"] and got["seconds"] == 1.0 and got["sound"].endswith(".m4a")
    folder = shelf / f"media_{A}" / "library"
    assert set(np.round(grey(folder / got["file"]) / 20) * 20) == {100} and not list((shelf.parent / "TEMP").glob("lift_*"))
    rest = pipeline.recut(quiet, A, cards(), {"clips": [[60, 90, 0]]})
    assert shades(shelf, rest) == (90, [20, 60, 140])
    with pytest.raises(ValueError, match="Apply the cuts first"):
        pipeline.lift(quiet, A, "", 60, 90, "Clip")
    back = pipeline.add_to_line(quiet, A, [{"path": str(folder / got["file"]), "name": "Clip", "copy": True, "from": 0.2, "to": 0.7}], None, rest["captions"], {"clips": rest["clips"]})
    assert back["duration"] == 3.5 and back["total_frames"] == 150 and back["clips"][1:] == [[120, 126, 0], [141, 150, 0]]  # as it was trimmed there; the rest can be pulled out again


def test_line_counts_are_kept(shelf):
    pipeline.save_edits(A, {"rows": {"video": 2, "sound": 1}})
    assert pipeline.view(pipeline.load(A))["rows"] == {"video": 2, "sound": 1}


def test_people_are_cut_out_only_once_per_frame(tmp_path):
    p = {"job_id": A, "source": "x.mp4", "total_frames": 100, "segments": [(0, 10), (50, 60)]}
    first, second = str(tmp_path / "cut_1.people"), str(tmp_path / "cut_2.people")
    reel._write_people(first, {3: b"three", 12: b"fifty-two"})
    reel.remember_people(p, str(tmp_path), first)
    p["segments"] = [(48, 56), (2, 5)]  # moved and trimmed
    reel.recall_people(p, str(tmp_path), second)
    assert reel._read_people(second) == {4: b"fifty-two", 9: b"three"}
    reel.recall_people({**p, "job_id": "b" * 12}, str(tmp_path), str(tmp_path / "other.people"))
    assert reel._read_people(str(tmp_path / "other.people")) == {}
