"""Exporter regressions: caption cards, highlight boxes, Tamil glyphs and the roto composite, read back from real frames."""

import subprocess

import numpy as np
import pytest

from services import roto
from services.rendering import _render_captions, tamil_safe_style

W, H = 360, 640
STYLE = {"fontFamily": "Poppins", "fontWeight": 900, "fontSize": 30, "xPercent": 50, "yPercent": 50, "color": "#ffffff",
         "strokeWidth": 0, "shadowType": "none", "transition": "None", "maxWordsPerLine": 3, "highlightMode": "none"}


def clip(path, color, seconds=0.4):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s={W}x{H}:r=30:d={seconds}",
                    "-pix_fmt", "yuv420p", str(path)], check=True)
    return str(path)


def frame(path):
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.2", "-i", str(path), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(p.stdout, np.uint8).reshape(H, W, 3).astype(int)


def caption(text, **extra):
    return [{"start": 0, "end": 1, "translated_text": text, "keywords": [], "words": [], **extra}]


def near(img, rgb, tol=40):
    return (np.abs(img - np.array(rgb)).max(axis=2) < tol)


def test_white_pill_is_white_with_dark_text(tmp_path):
    style = {**STYLE, "color": "#0b0b0b", "backgroundColor": "#ffffff", "borderStyle": 3, "bgPadding": 12, "bgRadius": 14}
    img = frame(_render_captions(clip(tmp_path / "v.mp4", "0x808080"), caption("one two"), style, str(tmp_path)))
    white, dark = near(img, (255, 255, 255)), near(img, (11, 11, 11))
    assert white.sum() > 3000 and 300 < dark.sum() < white.sum()
    ys, xs = np.nonzero(white)
    assert not white[ys.min() + 1, xs.min() + 1]  # rounded corner


def test_highlight_box_hugs_one_line(tmp_path):
    style = {**STYLE, "highlightMode": "box", "highlightBg": "#e11d2e", "highlightTextColor": "#ffffff", "bgRadius": 7}
    img = frame(_render_captions(clip(tmp_path / "v.mp4", "0x202020"), caption("video editing", keywords=["editing"]), style, str(tmp_path)))
    ys, xs = np.nonzero(near(img, (225, 29, 46)))
    em = 30 * H / 520
    assert len(ys) and ys.max() - ys.min() < em * 1.3 and xs.min() > W * 0.4 and abs((ys.max() + ys.min()) / 2 - H / 2) < em * 0.15


def test_tamil_uses_a_tamil_font_and_real_glyphs(tmp_path):
    caps = caption("வீடியோ")
    style = tamil_safe_style({**STYLE, "letterSpacing": 3}, caps)
    assert style["fontFamily"] == "Anek Tamil" and style["letterSpacing"] == 0
    a, b = (frame(_render_captions(clip(tmp_path / f"{i}.mp4", "black"), caption(t), style, str(tmp_path)))
            for i, t in enumerate(("வீடியோ", "ரொம்பவ")))
    assert (a > 128).sum() > 500 and (np.abs(a - b) > 128).sum() > 500  # not the same row of missing-glyph boxes


@pytest.mark.parametrize("side,want", [("left", (255, 0, 0)), ("right", (0, 0, 255))])
def test_person_is_laid_over_the_text_exactly(tmp_path, side, want):
    text, clean = clip(tmp_path / "t.mp4", "blue"), clip(tmp_path / "c.mp4", "red")
    matte = str(tmp_path / "m.mp4")
    half = np.zeros((H // 2, W // 2), np.uint8)
    half[:, : W // 4] = 255
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W // 2}x{H // 2}", "-r", "30", "-i", "-",
                    "-vf", "scale=in_range=full:out_range=limited,format=yuv420p", "-color_range", "tv", matte],
                   input=half.tobytes() * 12, check=True)
    img = frame(roto.put_person_in_front(text, clean, matte, str(tmp_path / "o.mp4")))
    x = W // 8 if side == "left" else W * 7 // 8
    assert np.abs(img[H // 2, x] - np.array(want)).max() < 12
