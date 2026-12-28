"""Videos go out in small pieces: what a browser does not take must not have been sent."""

import pytest
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient

from services.pieces import MB, Pieces, piece

CHROME, FIREFOX = "Mozilla/5.0 Chrome/140.0 Safari/537.36", "Mozilla/5.0 Gecko/20100101 Firefox/140.0"
DATA = bytes(range(256)) * (4096 * 10 + 5)  # a little over 10 MB


@pytest.fixture
def ask(tmp_path):
    for name in ("clip.mp4", "list.json"):
        (tmp_path / name).write_bytes(DATA)
    app = FastAPI()
    app.add_middleware(Pieces)
    app.mount("/uploads", StaticFiles(directory=tmp_path))
    app.mount("/exports", StaticFiles(directory=tmp_path))
    client = TestClient(app)
    return lambda want, path="/uploads/clip.mp4", agent=CHROME: client.get(path, headers={"user-agent": agent, **({"range": want} if want else {})})


def test_a_jump_gets_a_short_piece_that_says_how_long_the_video_is(ask):
    for start in (0, 1, 3 * MB - 10, 5 * MB + 32768):
        r = ask(f"bytes={start}-")
        end = piece(start)
        assert r.status_code == 206 and r.headers["content-range"] == f"bytes {start}-{end}/{len(DATA)}" and r.content == DATA[start:end + 1]
        assert MB // 2 <= len(r.content) <= 1.5 * MB and (end + 1) % MB == 0


def test_playing_on_gives_the_whole_video_in_a_few_pieces(ask):
    got, asked = b"", 0
    while len(got) < len(DATA):
        got, asked = got + ask(f"bytes={len(got)}-").content, asked + 1
    assert got == DATA and asked <= 4


def test_everything_else_stays_as_it_is(ask):
    assert ask("bytes=0-1").content == DATA[:2] and ask("bytes=100-9000000").content == DATA[100:9000001]  # Safari names the end
    assert ask("bytes=-500").content == DATA[-500:] and ask(None).content == DATA
    assert len(ask("bytes=0-", agent=FIREFOX).content) == len(DATA)
    assert len(ask("bytes=0-", path="/uploads/list.json").content) == len(DATA)
    assert len(ask("bytes=2000000-", path="/exports/clip.mp4").content) == len(DATA) - 2000000  # a download that goes on after a break
    assert ask(f"bytes={len(DATA)}-").status_code == 416


def test_the_pictures_along_the_track_come_as_one_small_image(tmp_path):
    """Red, then blue: the pictures follow the video, and a new version of the video gets new ones."""
    import os
    import subprocess

    from PIL import Image

    from services import pieces
    from services.audio import get_ffmpeg_bin

    clip = str(tmp_path / "cut_x_1.mp4")
    subprocess.run([get_ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=180x320:d=2:r=30", "-f", "lavfi", "-i", "color=blue:s=180x320:d=2:r=30",
                    "-filter_complex", "[0][1]concat", "-g", "15", "-pix_fmt", "yuv420p", clip], check=True)
    out = pieces.strip(clip, 12)
    im = Image.open(out).convert("RGB")
    assert im.height == 76 and im.width % 12 == 0 and os.path.getsize(out) < 60000
    w = im.width // 12
    seen = ["red" if r > b else "blue" for r, _, b in (im.getpixel((i * w + w // 2, 38)) for i in range(12))]
    assert seen[:5] == ["red"] * 5 and seen[7:] == ["blue"] * 5
    before = os.path.getmtime(out)
    assert pieces.strip(clip, 12) == out and os.path.getmtime(out) == before
    os.utime(clip, (before + 5, before + 5))
    pieces.strip(clip, 12)
    assert os.path.getmtime(out) != before
    assert pieces.strip(str(tmp_path / "none.mp4"), 12) is None and pieces.strip(str(tmp_path / ".env"), 12) is None
    (tmp_path / "broken.mp4").write_bytes(b"no video")
    assert pieces.strip(str(tmp_path / "broken.mp4"), 12) is None and not list(tmp_path.glob("*.part*"))
