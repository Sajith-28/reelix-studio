"""One word of a caption with a place, size, angle and font of its own: the export puts it where the editor showed it, and nothing else moves."""

import json
import os
import shutil
import subprocess

import numpy as np
import pytest

from services import rendering

W, H = 540, 960
BASE = {"fontFamily": "Anton", "fontWeight": 400, "fontSize": 30, "color": "#ffffff", "highlightColor": "#ff0000", "strokeWidth": 0, "shadowType": "none", "karaoke": False,
        "maxWordsPerLine": 3, "textTransform": "uppercase", "transition": "None", "xPercent": 50, "yPercent": 50, "lineHeight": 1.05, "activeScale": 1}
STYLES = {"plain": {}, "duo": {"captionLayout": "duo", "accentFontFamily": "Playfair Display", "accentItalic": True, "accentScale": 1.4, "duoPull": 0.2}, "box": {"highlightMode": "box", "highlightBg": "#ff0000", "highlightTextColor": "#ff0000"},
          "shadow": {"shadowType": "cinematic", "shadowBlur": 6, "strokeWidth": 2}, "rows": {"maxWordsPerLine": 1, "textAlign": "left"}}


@pytest.fixture(scope="module")
def black(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("own") / "black.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r=10:d=0.5", "-pix_fmt", "yuv420p", path], check=True)
    return path


def picture(black, tmp_path, style, look=None, word=1):
    words = [{"word": w, "start": 0.0, "end": 0.5} for w in ("romba", "nalla", "irukku")]
    if look:
        words[word]["look"] = look
    # the last word is the highlighted one: red, so that it can be told from the white ones
    out = rendering._render_captions(black, [{"id": 1, "start": 0, "end": 0.5, "translated_text": "romba nalla irukku", "words": words, "keywords": ["irukku"]}],
                                     {**BASE, **STYLES[style]}, str(tmp_path))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.2", "-i", out, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(H, W, 3).astype(int)


def spot(mask):
    y, x = np.nonzero(mask)
    return np.array([(x.min() + x.max()) / 2, (y.min() + y.max()) / 2, x.max() - x.min(), y.max() - y.min()], float)


red = lambda im: (im[..., 0] > 130) & (im[..., 1] < 90)  # noqa: E731


@pytest.mark.parametrize("style", STYLES)
def test_a_moved_word_lands_where_it_was_put_and_the_others_stay(black, tmp_path, style):
    before, after = picture(black, tmp_path, style, word=2), picture(black, tmp_path, style, {"dx": -0.1, "dy": 0.25}, 2)
    a, b = spot(red(before)), spot(red(after))
    assert np.allclose(b[:2] - a[:2], [-0.1 * W, 0.25 * H], atol=2.0), (a, b)
    assert np.allclose(b[2:], a[2:], atol=3)
    upper = slice(0, int(H * 0.62))
    white = lambda im: im[upper].min(axis=2) > 150  # noqa: E731
    assert np.abs(spot(white(before)) - spot(white(after))).max() <= 1.0


def test_size_angle_and_font(black, tmp_path):
    before = spot(red(picture(black, tmp_path, "plain", word=2)))
    large = spot(red(picture(black, tmp_path, "plain", {"size": 1.5}, 2)))
    assert np.allclose(large[2:] / before[2:], 1.5, atol=0.06) and np.allclose(large[:2], before[:2], atol=2.5)
    turned = spot(red(picture(black, tmp_path, "plain", {"rot": 90, "dx": -0.1}, 2)))
    assert np.allclose(turned[2:], before[[3, 2]], atol=4) and abs(turned[0] - before[0] + 0.1 * W) < 3 and abs(turned[1] - before[1]) < 3
    other = spot(red(picture(black, tmp_path, "plain", {"font": "Unbounded"}, 2)))
    assert other[2] > before[2] * 1.2


def test_a_look_that_changes_nothing_changes_nothing(black, tmp_path):
    assert rendering.word_look({"look": {"dx": 0, "dy": 0, "size": 1, "rot": 0}}) is None and rendering.word_look({"look": "x"}) is None and rendering.word_look({}) is None
    assert np.array_equal(picture(black, tmp_path, "duo"), picture(black, tmp_path, "duo", {"dx": 0, "size": 1}))


def test_the_editor_keeps_looks_with_their_words():
    if not shutil.which("node"):
        pytest.skip("needs Node")
    lib = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "src", "lib", "captionText.js")).replace("\\", "/")
    code = f"""import * as t from 'file:///{lib.lstrip('/')}';
        const c = {{ id: 1, start: 0, end: 3, translated_text: 'romba nalla irukku', words: ['romba', 'nalla', 'irukku'].map((word, i) => ({{ word, start: i, end: i + 1 }})) }};
        const a = t.withLook(c, 1, {{ dx: 0.1, dy: 0, size: 1, rot: 0 }}); const looks = (x) => x.words.map((w) => [w.word, w.look?.dx ?? null]);
        console.log(JSON.stringify([looks(a), looks(t.withWord(a, 0, 'super')), looks(t.withText(a, 'idhu romba nalla irukku da')), looks(t.withLook(a, 1, null)), t.splitCaption(a, 1).map(looks), t.lookOf({{ look: {{ dx: 9, size: 'x' }} }}).dx, looks(t.withLook({{ ...c, words: [] }}, 2, {{ dx: 0.2 }}))]));"""
    done = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr[-600:]
    assert json.loads(done.stdout) == [
        [["romba", None], ["nalla", 0.1], ["irukku", None]], [["super", None], ["nalla", 0.1], ["irukku", None]],
        [["idhu", None], ["romba", None], ["nalla", 0.1], ["irukku", None], ["da", None]], [["romba", None], ["nalla", None], ["irukku", None]],
        [[["romba", None]], [["nalla", 0.1], ["irukku", None]]], 1.5, [["romba", None], ["nalla", None], ["irukku", 0.2]]]


def test_looks_survive_a_new_cut():
    from services import captions, roughcut
    whole = roughcut.TimeMap([(0, 90)], 30.0)
    card = {"id": 1, "start": 0.0, "end": 3.0, "translated_text": "a b c", "words": [{"word": w, "start": float(i), "end": i + 1.0, "look": {"dx": 0.1 * i}} for i, w in enumerate("abc")]}
    moved = captions.carry_over([card], whole, roughcut.TimeMap([(30, 90)], 30.0))
    assert [(w["word"], w["look"]["dx"]) for w in moved[0]["words"]] == [("b", 0.1), ("c", 0.2)]
