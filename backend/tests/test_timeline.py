"""The timeline: clips cut or brought back by hand, sound levels, text lines and titles that follow a new cut."""

import os
import subprocess

import numpy as np
import pytest

from services import captions as cap, cutter, kinetic, lanes, pipeline, rendering, roughcut, studio

A = "aaaaaaaaaaaa"
quiet = lambda s, f: None  # noqa: E731


def test_painting_keeps_ranges_apart_and_joins_equal_ones():
    r = lanes.paint(lanes.paint([], 10, 40, 0), 20, 30, 1)
    assert r == [[10, 20, 0], [20, 30, 1], [30, 40, 0]]
    assert lanes.paint(r, 20, 30, 0) == [[10, 40, 0]] and lanes.paint(r, 15, 35) == [[10, 15, 0], [35, 40, 0]]
    assert lanes.tidy([[5, 500, 7], ["x", 1, 1], [3], [9, 2, 0], [50, 60, float("nan")]], 100) == [[5, 100, 1.0]]


def test_clips_by_hand_beat_every_other_choice():
    words = [{"text": t, "start": i, "end": i + 0.8} for i, t in enumerate("abcd")]
    cuts = [{"start": 1.0, "end": 2.0, "enabled": True}]
    assert roughcut.keep_segments(cuts, words, 30, 120, {}, []) == [(0, 30), (60, 120)]
    assert roughcut.keep_segments(cuts, words, 30, 120, {"0": "keep"}, [[0, 15, 0], [45, 60, 1]]) == [(15, 30), (45, 120)]
    with pytest.raises(ValueError, match="Nothing would be left"):
        roughcut.keep_segments(cuts, words, 30, 120, {}, [[0, 120, 0]])


def test_captions_on_different_lines_do_not_shorten_each_other():
    def card(a, b, line=0):
        return {"start": a, "end": b, "translated_text": "x", "words": [], "line": line}
    out = cap.finish([card(0, 3), card(1, 2, 1), card(2.9, 4)], 10)
    assert [(c["start"], c["end"], c["line"]) for c in out] == [(0, 2.9, 0), (1, 2, 1), (2.9, 4, 0)]
    assert [c["line"] for c in cap.regroup([{**card(1, 2, 1), "translated_text": "stay here"}, {**card(0, 1), "translated_text": "hello"}]) if c.get("line")] == [1]


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    for name in ("UPLOADS", "PROJECTS", "TEMP"):
        (tmp_path / name).mkdir()
        monkeypatch.setattr(pipeline, name, str(tmp_path / name))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=180x320:r=30:d=4", "-f", "lavfi", "-i", "sine=d=4", "-pix_fmt", "yuv420p", str(tmp_path / "UPLOADS" / f"video_{A}.mp4")], check=True)

    def add(**more):
        words = [{"text": t, "say": t, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, t in enumerate("one two three four five six seven".split())]
        pipeline.save({"job_id": A, "source": f"video_{A}.mp4", "cut": f"cut_{A}_1.mp4", "revision": 1, "filename": "IMG_1.MOV", "language": "en", "target": "English", "engine": "x", "ai_engine": None,
                       "width": 180, "height": 320, "transfer": "", "client": None, "has_audio": True, "fps": [30, 1], "total_frames": 120, "words": words, "mistakes": [], "db": [-20.0] * 200,
                       "settings": {}, "overrides": {}, "cuts": [], "captions": [], "segments": [[0, 120]], **more})
    return add


def cards():
    return [{"id": 1, "start": 0.0, "end": 0.9, "translated_text": "one two", "words": [{"word": "one", "start": 0.0, "end": 0.4}, {"word": "two", "start": 0.5, "end": 0.9}]},
            {"id": 2, "start": 2.0, "end": 2.9, "translated_text": "five six", "line": 1, "words": [{"word": "five", "start": 2.0, "end": 2.4}, {"word": "six", "start": 2.5, "end": 2.9}]}]


def test_a_clip_deleted_on_the_timeline_moves_everything_after_it(shelf):
    shelf()
    got = pipeline.recut(quiet, A, cards(), {"clips": [[30, 60, 0]]})
    assert got["segments"] == [(0, 30), (60, 120)] and got["auto"] == [(0, 120)] and got["clips"] == [[30, 60, 0]] and got["duration"] == 3
    assert [(c["start"], c["translated_text"], c.get("line", 0)) for c in got["captions"]] == [(0.0, "one two", 0), (1.0, "five six", 1)]
    assert pipeline.load(A)["clips"] == [[30, 60, 0]]
    again = pipeline.recut(quiet, A, got["captions"], {"clips": []})  # and brought back
    assert again["duration"] == 4 and again["captions"][-1]["start"] == 2.0


def test_the_newest_click_wins(shelf):
    shelf(clips=[[30, 60, 0]], segments=[[0, 30], [60, 120]])
    got = pipeline.recut(quiet, A, [], {"overrides": {"2": "keep"}, "clips": [[30, 60, 0]]})  # "three" is spoken from frame 30 to 42
    assert any(a <= 30 and b >= 42 for a, b in got["segments"]), got["segments"]


def test_nothing_is_written_when_everything_was_deleted(shelf):
    shelf()
    with pytest.raises(ValueError, match="Nothing would be left"):
        pipeline.recut(quiet, A, [], {"clips": [[0, 120, 0]]})
    assert "clips" not in pipeline.load(A) and pipeline.load(A)["segments"] == [[0, 120]]


def test_timeline_edits_are_saved_with_the_project(shelf):
    shelf()
    pipeline.save_edits(A, {"clips": [[3, 9, 0]], "splits": [50], "sound": [[0, 10, 0.4]], "lines": 3})
    p = pipeline.load(A)
    v = pipeline.view(p)
    assert (v["clips"], v["splits"], v["sound"], v["lines"]) == ([[3, 9, 0]], [50], [[0, 10, 0.4]], 3)
    pipeline.save_edits(A, {"clips": [], "sound": []})
    assert pipeline.load(A)["clips"] == [] and pipeline.load(A)["splits"] == [50]


def test_titles_with_their_own_times_follow_a_new_cut():
    old, new = roughcut.TimeMap([(0, 300)], 30), roughcut.TimeMap([(0, 60), (120, 300)], 30)
    plan, options = lanes.carry_times([{"id": "a", "t0": 5.0, "t1": 6.0}, {"id": "b", "t0": 2.5, "t1": 3.5, "moved": 1}, {"id": "c"}, {"id": "d", "t1": 8.0}],
                                      {"zooms": [{"at": 7.0, "size": 1.1}], "logo": True}, old, new)
    assert plan[0] == {"id": "a", "t0": 3.0, "t1": 3.999} and plan[1] == {"id": "b"} and plan[2] == {"id": "c"} and plan[3]["t1"] == 5.999
    assert options == {"zooms": [{"at": 7.0, "size": 1.1}], "logo": True}  # those are kept by their place in the recording


def test_the_lines_of_a_moved_title_go_along():
    words = [{"text": "x", "start": float(i), "end": i + 0.5} for i in range(8)]
    e = {"id": "s", "type": "specs", "w0": 2, "w1": 4, "lines": [{"text": "8GB RAM", "w": 2}, {"text": "512GB SSD", "w": 4}]}
    tmap = roughcut.TimeMap([(0, 240)], 30)
    home = studio.timed([e], words, tmap)[0]
    there = studio.timed([{**e, "t0": home["start"] - 1, "t1": home["end"] - 1, "moved": -1}], words, tmap)[0]
    assert [round(ln["at"] - there["start"], 3) for ln in there["lines"]] == [round(ln["at"] - home["start"], 3) for ln in home["lines"]]


def level(path, a, b):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(a), "-t", str(b - a), "-i", path, "-map", "0:a", "-ac", "1", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return float(np.sqrt((np.frombuffer(raw, np.int16).astype(float) ** 2).mean()))


def test_sound_levels_change_only_their_part(tmp_path):
    path = str(tmp_path / "v.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=64x64:r=30:d=4", "-f", "lavfi", "-i", "sine=d=4", "-ac", "2", "-pix_fmt", "yuv420p", path], check=True)
    full = level(path, 0.2, 0.8)
    lanes.set_sound(path, [[1.0, 1.5, 0], [1.5, 2.0, 0], [3.0, 4.0, 0.5]], 4.0)
    assert level(path, 0.2, 0.8) == pytest.approx(full, rel=0.05) and level(path, 1.1, 1.9) < full * 0.01
    assert level(path, 2.2, 2.8) == pytest.approx(full, rel=0.05) and level(path, 3.2, 3.8) == pytest.approx(full / 2, rel=0.08)
    assert not os.path.exists(path + ".sound.mp4") and lanes.sound_filter([[0, 4, 1]], 4) == "" and lanes.sound_filter([["x"]], 4) == ""


@pytest.mark.parametrize("style", [{"yPercent": 76, "fontSize": 30, "fontFamily": "Montserrat"}, {"yPercent": 76, "fontSize": 30, "fontFamily": "Montserrat", "kinetic": True}])
def test_two_text_lines_are_drawn_apart_at_the_same_time(style, tmp_path):
    path = str(tmp_path / "v.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x202020:s=270x480:r=30:d=1", "-f", "lavfi", "-i", "sine=d=1", "-pix_fmt", "yuv420p", path], check=True)

    def rows(captions):
        out = rendering.render_captioned_video(path, captions, {"color": "#ffffff", "transition": "None", "shadowType": "none", **style}, str(tmp_path))
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.7", "-i", out, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
        return set(np.where((np.frombuffer(raw, np.uint8).reshape(480, 270) > 170).any(axis=1))[0] // 4)
    one = {"id": 1, "start": 0, "end": 1, "translated_text": "Hello", "words": []}
    two = {"id": 2, "start": 0, "end": 1, "translated_text": "World", "words": [], "line": 1}
    low, high, both = rows([one]), rows([two]), rows([one, two])
    assert low and high and max(high) < min(low) and both == low | high
    assert kinetic.is_kinetic(style) == bool(style.get("kinetic"))


def test_the_waveform_gets_finer_with_length():
    assert len(cutter.peaks(np.ones((cutter.RATE * 60, 2), np.int16))) == 1500 and len(cutter.peaks(np.ones((cutter.RATE, 2), np.int16))) == 600
