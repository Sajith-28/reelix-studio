"""Earlier projects: listed while their video exists, saved by themselves, opened as they were left."""

import json
import os
import subprocess

import pytest

from services import cutter, pipeline

A, B, C = "aaaaaaaaaaaa", "bbbbbbbbbbbb", "cccccccccccc"


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    for name in ("UPLOADS", "PROJECTS", "TEMP"):
        (tmp_path / name).mkdir()
        monkeypatch.setattr(pipeline, name, str(tmp_path / name))
    monkeypatch.setattr(pipeline.cap, "carry_over", lambda cards, old, new: cards)
    monkeypatch.setattr(pipeline.cap, "finish", lambda cards, seconds: cards)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=180x320:r=30:d=4", "-f", "lavfi", "-i", "sine=d=4", "-pix_fmt", "yuv420p", str(tmp_path / "UPLOADS" / f"video_{A}.mp4")], check=True)

    def add(job, **more):
        words = [{"text": t, "say": t, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, t in enumerate("one two three four five six seven".split())]
        p = {"job_id": job, "source": f"video_{job}.mp4", "cut": f"cut_{job}_1.mp4", "revision": 1, "filename": "IMG_1.MOV", "language": "ta", "target": "Tanglish", "engine": "x", "ai_engine": None,
             "width": 180, "height": 320, "transfer": "", "client": "demo", "has_audio": True, "fps": [30, 1], "total_frames": 120, "words": words, "mistakes": [], "db": [-20.0] * 200,
             "settings": {}, "overrides": {}, "cuts": [], "captions": [{"id": 1}], "segments": [[0, 90]], "plan": [{"id": "e1"}], "options": {"logo": True}, **more}
        pipeline.save(p)
        return p
    return tmp_path, add


def test_only_projects_with_a_video_are_listed(shelf):
    folder, add = shelf
    add(A), add(B), add(C, saved=9e9, name="Newest")
    (folder / "UPLOADS" / f"cut_{C}_1.mp4").write_bytes(b"x" * 1000)
    (folder / "PROJECTS" / "broken.json").write_text("{", encoding="utf-8")
    got = pipeline.projects()
    assert [(p["id"], p["name"], p["cut"], p["source"]) for p in got] == [(C, "Newest", True, False), (A, "IMG_1", False, True)]
    os.remove(folder / "UPLOADS" / f"cut_{C}_1.mp4")
    assert [p["id"] for p in pipeline.projects()] == [A]
    assert pipeline.thumbnail(A).endswith(".jpg") and pipeline.thumbnail(B) is None


def test_edits_are_kept_and_captions_only_for_their_own_cut(shelf):
    _, add = shelf
    add(A)
    pipeline.save_edits(A, {"plan": [{"id": "e1", "dy": -0.4}], "options": {"logo_x": 0.2}, "name": "Shop reel", "style": {"font": "Poppins"}, "captions": [{"id": 7}]}, f"/uploads/cut_{A}_1.mp4?v=1")
    p = pipeline.load(A)
    assert p["plan"][0]["dy"] == -0.4 and p["options"] == {"logo": True, "logo_x": 0.2} and p["name"] == "Shop reel" and p["captions"] == [{"id": 7}]
    pipeline.save_edits(A, {"captions": [{"id": 99}], "plan": None}, f"/uploads/cut_{A}_0.mp4")
    assert pipeline.load(A)["captions"] == [{"id": 7}] and pipeline.load(A)["plan"][0]["dy"] == -0.4


def test_a_project_opens_as_it_was_left_even_without_its_cut(shelf):
    folder, add = shelf
    add(A), add(B)
    pipeline.save_edits(A, {"plan": [{"id": "e1", "dy": -0.4}], "style": {"font": "Poppins"}, "name": "Shop reel"})
    got = pipeline.reopen(lambda s, f: None, A)  # only the original is there
    assert got["plan"][0]["dy"] == -0.4 and got["name"] == "Shop reel" and got["style"] == {"font": "Poppins"}
    assert (folder / "UPLOADS" / os.path.basename(got["video_url"])).stat().st_size > 1000 and got["duration"] == 3.0
    with pytest.raises(ValueError, match="deleted"):
        pipeline.reopen(lambda s, f: None, B)


def test_a_title_moved_while_clips_are_removed_is_not_lost(shelf, monkeypatch):
    folder, add = shelf
    add(A)
    real = cutter.render_cut

    def slow(*a, **k):
        pipeline.save_edits(A, {"plan": [{"id": "e1", "dy": -0.7}]}, f"/uploads/cut_{A}_1.mp4")  # the editor goes on working
        return real(*a, **k)
    monkeypatch.setattr(pipeline.cutter, "render_cut", slow)
    before = pipeline.load(A)["segments"]
    got = pipeline.recut(lambda s, f: None, A, [{"id": 1}], {}, {"2": "cut", "3": "cut"}, None)
    p = json.loads((folder / "PROJECTS" / f"{A}.json").read_text(encoding="utf-8"))
    assert p["plan"][0]["dy"] == -0.7 and p["segments"] != before and got["plan"][0]["dy"] == -0.7


def test_missing_original_is_said_plainly(shelf):
    folder, add = shelf
    add(C)
    (folder / "UPLOADS" / f"cut_{C}_1.mp4").write_bytes(b"x")
    with pytest.raises(ValueError, match="original video"):
        pipeline.recut(lambda s, f: None, C, [], {}, {"2": "cut"}, None)
    with pytest.raises(ValueError, match="Full HD"):
        pipeline.client_render(lambda s, f: None, C, [], {}, True, str(folder), "4k")
