"""Pictures, clips and sounds put anywhere on the timeline."""

import io
import os
import subprocess

import numpy as np
import pytest
from PIL import Image

from services import clients, inserts, pipeline, rendering, roughcut

A = "aaaaaaaaaaaa"


def run(*args):
    return subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True, capture_output=True).stdout


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(inserts, "UPLOADS", str(tmp_path))
    video = str(tmp_path / "v.mp4")
    run("-f", "lavfi", "-i", "color=c=0x101010:s=180x320:r=30:d=4", "-f", "lavfi", "-i", "sine=f=300:d=4", "-ac", "2", "-pix_fmt", "yuv420p", video)
    clip = str(tmp_path / "clip.mp4")
    run("-f", "lavfi", "-i", "color=c=0x0000ff:s=320x180:r=25:d=1", "-f", "lavfi", "-i", "sine=f=2000:d=1", "-ac", "2", "-pix_fmt", "yuv420p", clip)
    return tmp_path, video, clip, inserts.pack_of(A)


def frame(path, t, w=180, h=320):
    return np.frombuffer(run("-ss", str(t), "-i", path, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"), np.uint8).reshape(h, w, 3).astype(int)


def level(path, a, b, near):
    """How loud the tone of `near` Hz is between two moments."""
    x = np.frombuffer(run("-ss", str(a), "-t", str(b - a), "-i", path, "-map", "0:a", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"), np.int16).astype(float)
    f = np.abs(np.fft.rfft(x)) / len(x)
    k = round(near * len(x) / 16000)
    return float(f[max(0, k - 5):k + 6].max())


def png(size, colour, exif=None):
    out = io.BytesIO()
    im = Image.new("RGB" if len(colour) == 3 else "RGBA", size, colour)
    im.save(out, "JPEG", exif=exif) if exif else im.save(out, "PNG")
    return out.getvalue()


def test_photos_are_kept_upright_and_see_through_ones_stay_so(desk):
    _, _, _, pack = desk
    exif = Image.Exif()
    exif[0x0112] = 6  # held sideways
    assert inserts.store(pack, "Shop.JPG", png((400, 200), (255, 0, 0), exif))["ratio"] == 0.5
    logo = inserts.store(pack, "logo.png", png((100, 100), (255, 0, 0, 90)))
    assert logo["file"].endswith(".png") and inserts.store(pack, "plain.png", png((100, 100), (255, 0, 0, 255)))["file"].endswith(".jpg")
    with pytest.raises(ValueError, match="could not be read"):
        inserts.store(pack, "notes.jpg", b"not a picture")
    with pytest.raises(ValueError):
        inserts.pack_of("../x")


def test_pictures_and_clips_stand_where_they_were_put(desk):
    folder, video, clip, pack = desk
    red = inserts.store(pack, "red.png", png((300, 200), (255, 0, 0)))
    blue = inserts.store(pack, "blue.mp4", open(clip, "rb").read())
    assert blue["video"] and blue["seconds"] == 1.0 and red["seconds"] is None
    items = inserts.usable([
        {"file": red["file"], "start": 0.5, "end": 1.5, "layout": "card", "cx": 0.5, "cy": 0.25, "cw": 0.5, "ar": 1.5},
        {"file": blue["file"], "start": 2.0, "end": 3.6, "layout": "full"}, {"file": "gone.jpg", "start": 0, "end": 1}, {"file": red["file"], "start": 9, "end": 10}], pack, 4.0)
    assert len(items) == 2
    out = inserts.draw(video, items, str(folder / "out.mp4"))
    before, card, after, full, later = (frame(out, t) for t in (0.2, 1.0, 1.7, 3.3, 3.8))
    assert before.max() < 40 and after.max() < 40 and later.max() < 40
    assert card[80, 90, 0] > 200 and card[80, 90, 1] < 60 and card[200, 90].max() < 40 and card[80, 20].max() < 40  # half as wide as the video, in its upper part
    assert (full[..., 2] > 200).mean() > 0.99  # a one second clip goes on for as long as its block
    assert abs(float(rendering.get_video_info(out)["duration"]) - 4) < 0.05


def test_captions_lie_over_the_pictures(desk):
    folder, video, _, pack = desk
    white = inserts.store(pack, "red.png", png((300, 300), (200, 0, 0)))
    items = inserts.usable([{"file": white["file"], "start": 0, "end": 4, "layout": "full"}], pack, 4.0)
    out = rendering.render_captioned_video(video, [{"id": 1, "start": 0, "end": 4, "translated_text": "HELLO", "words": []}],
                                           {"color": "#ffffff", "transition": "None", "shadowType": "none", "yPercent": 50, "fontFamily": "Montserrat", "fontSize": 40}, str(folder), placed=items)
    f = frame(out, 2)
    assert (f.min(axis=2) > 200).sum() > 100 and (f[..., 0] > 150).mean() > 0.95 and not list(folder.glob("placed_*"))


@pytest.mark.parametrize("style", [{}, {"mixBlendMode": "difference"}])
def test_a_picture_behind_the_person_is_covered_by_them(desk, monkeypatch, style):
    """Matte: the person is the left half. The picture fills the upper part, so only its right half may be seen; the front one lies over both."""
    folder, video, _, pack = desk
    matte = str(folder / "matte.mp4")
    run("-f", "lavfi", "-i", "color=c=black:s=90x160:r=30:d=4", "-vf", "drawbox=x=0:y=0:w=45:h=160:color=white:t=fill,scale=in_range=full:out_range=limited,format=yuv420p", "-color_range", "tv", matte)
    from services import roto
    seen = []
    monkeypatch.setattr(roto, "matte_for", lambda v, spans, d, p=None: seen.append(spans) or {"path": matte})
    red, green = inserts.store(pack, "r.png", png((300, 300), (255, 0, 0))), inserts.store(pack, "g.png", png((300, 300), (0, 255, 0)))
    items = inserts.usable([{"file": red["file"], "start": 1, "end": 3, "layout": "card", "behind": True, "cx": 0.5, "cy": 0.25, "cw": 0.9, "ar": 1.2},
                            {"file": green["file"], "start": 1, "end": 3, "layout": "card", "cx": 0.5, "cy": 0.85, "cw": 0.3, "ar": 1}], pack, 4.0)
    out = rendering.render_captioned_video(video, [], {"transition": "None", "yPercent": 60, **style}, str(folder), placed=items)
    f, later = frame(out, 2), frame(out, 3.5)
    assert seen == [[{"start": 1.0, "end": 3.0, "behind": True}]]
    assert f[80, 130, 0] > 200 and f[80, 50].max() < 60 and f[272, 90, 1] > 180 and later.max() < 50
    assert not list(folder.glob("placed_*")) and not list(folder.glob("roto_*"))


def test_added_sound_is_mixed_in_at_its_place(desk):
    folder, video, clip, pack = desk
    got = inserts.with_sound(A, pack, inserts.store(pack, "talk.mp4", open(clip, "rb").read()))
    assert got["sound"].endswith(".m4a") and got["sound_url"] == f"/uploads/media_{A}/sound/{got['sound']}" and len(got["peaks"]) == 60
    added = inserts.tracks(A, [{"sound": got["sound"], "start": 2.0, "end": 3.0, "vol": 0.5}, {"sound": "gone.m4a", "start": 0, "end": 1}, {"sound": got["sound"], "start": 0, "end": 1, "vol": 0}], 4.0)
    assert len(added) == 1
    base, full = level(video, 0.2, 0.8, 300), level(clip, 0.2, 0.8, 2000)
    inserts.mix(video, [[0, 1, 0]], added)
    assert level(video, 0.2, 0.8, 300) < base * 0.02 and level(video, 1.2, 1.8, 300) == pytest.approx(base, rel=0.06)
    assert level(video, 1.2, 1.8, 2000) < full * 0.02 and level(video, 2.2, 2.8, 2000) == pytest.approx(full / 2, rel=0.1) and level(video, 2.2, 2.8, 300) == pytest.approx(base, rel=0.06)


def test_files_without_sound_say_so(desk):
    folder, _, _, _ = desk
    silent = str(folder / "silent.mp4")
    run("-f", "lavfi", "-i", "color=c=red:s=64x64:d=1", silent)
    assert inserts.add_sound(A, "silent.mp4", silent) is None and not list((folder / f"media_{A}" / "sound").glob("*"))
    with pytest.raises(ValueError, match="not supported"):
        inserts.add_sound(A, "notes.txt", silent)


def test_everything_follows_a_new_cut():
    old, new = roughcut.TimeMap([(0, 300)], 30), roughcut.TimeMap([(0, 60), (120, 300)], 30)
    pictures = inserts.carry([{"id": "a", "start": 5, "end": 6}, {"id": "b", "start": 2.5, "end": 3.5}], old, new)
    assert pictures == [{"id": "a", "start": 3.0, "end": 3.999}]
    assert inserts.carry_sound([{"id": "m", "start": 1, "end": 9}, {"id": "n", "start": 5, "end": 6}], old, new) == [{"id": "m", "start": 1.0, "end": 8.0}, {"id": "n", "start": 3.0, "end": 4.0}]


def test_captions_are_written_for_an_added_clip(desk, monkeypatch):
    folder, _, clip, pack = desk
    got = inserts.with_sound(A, pack, inserts.store(pack, "talk.mp4", open(clip, "rb").read()))
    monkeypatch.setattr(pipeline, "TEMP", str(folder))
    monkeypatch.setattr(pipeline, "load", lambda job: {"job_id": A, "language": "en", "target": "English"})
    monkeypatch.setattr(pipeline.asr, "transcribe", lambda wav, spoken: {"language": "en", "words": [{"text": "Hello", "start": 0.1, "end": 0.4}, {"text": "friends", "start": 0.45, "end": 0.9}], "notes": [], "engine": "x"})
    monkeypatch.setattr(pipeline, "ask_json", lambda *a, **k: (None, "off"))
    monkeypatch.setattr(pipeline.cap, "ask_json", lambda *a, **k: (None, "off"), raising=False)
    cards = pipeline.captions_for(lambda s, f: None, A, got["sound"], 0, 1.0)["captions"]
    assert " ".join(c["translated_text"] for c in cards) == "Hello friends" and cards[0]["start"] < 0.3 and cards[-1]["end"] <= 1.0
    assert not list(folder.glob("added_*"))
    with pytest.raises(ValueError, match="no sound"):
        pipeline.captions_for(lambda s, f: None, A, "nothing.m4a", 0, 1.0)


def test_a_see_through_picture_never_turns_black_when_it_fills_the_frame():
    from services import compositor
    im = np.zeros((4, 4, 4), np.uint8)
    im[:2] = (10, 20, 30, 255)
    out = compositor.opaque(im)
    assert out.shape == (4, 4, 3) and tuple(out[0, 0]) == (10, 20, 30) and tuple(out[3, 3]) == (255, 255, 255) and compositor.opaque(out) is out


def test_the_library_of_a_project_is_its_own(desk):
    _, _, _, pack = desk
    inserts.store(pack, "a.png", png((10, 10), (1, 2, 3)), "shop")
    assert [v["tags"] for v in clients.library(pack).values()] == [["shop"]] and clients.library(inserts.pack_of("b" * 12)) == {}
    assert os.path.basename(pack["path"]) == f"media_{A}"


def test_video_lines_lie_under_the_overlays_and_a_later_line_on_top(desk):
    folder, video, _, pack = desk
    names = {k: inserts.store(pack, k + ".png", png((180, 320), c))["file"] for k, c in (("red", (255, 0, 0)), ("green", (0, 255, 0)), ("blue", (0, 0, 255)))}
    items = inserts.usable([{"file": names["blue"], "start": 0, "end": 4, "layout": "card", "cx": 0.5, "cy": 0.5, "cw": 0.4, "ar": 1}, {"file": names["green"], "start": 0, "end": 4, "layout": "full", "track": "video", "line": 1},
                            {"file": names["red"], "start": 0, "end": 4, "layout": "full", "track": "video", "line": 0}], pack, 4.0)
    f = frame(inserts.draw(video, items, str(folder / "out.mp4")), 2)
    assert f[20, 90, 1] > 200 and f[20, 90, 0] < 60 and f[160, 90, 2] > 200


def test_titles_stay_on_top_of_a_clip_on_a_video_line(tmp_path):
    from services import compositor
    d = tmp_path / "demo"
    (d / "library").mkdir(parents=True)
    Image.new("RGB", (270, 480), (0, 0, 200)).save(d / "library" / "blue.png")
    pack = {"id": "demo", "name": "Demo", "path": str(d), "handles": {"follow": "F", "followed": "F"}, "options": {}}
    st = compositor.Studio(pack, {"logo": False, "endcard": False}, 270, 480, 30.0, 5.0)
    clip = {"id": "v", "type": "media", "layout": "full", "file": "blue.png", "start": 0.0, "end": 4.0}
    title = {"id": "t", "type": "pair", "top": "Hi", "bottom": "Friends", "start": 0.0, "end": 3.0}
    base = np.full((480, 270, 3), 90, np.uint8)
    keys = st.zoom_plan([], [], None)
    alone = st.draw(base, 1.5, [clip, title], keys, lambda t: None).astype(int)
    lined = st.draw(base, 1.5, [{**clip, "track": "video"}, title], keys, lambda t: None).astype(int)
    assert (alone[..., 1] > 180).sum() == 0 and (lined[..., 1] > 180).sum() > 200 and lined[60, 135, 0] > 150  # a usual full-screen picture covers the titles, this one does not
