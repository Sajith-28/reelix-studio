"""Two-line captions: rows, fonts and colours, and the same rows in the browser code. Once as projects saved before the kinetic engine hold the style, once as the "Ameens Style" template is now."""

import json
import os
import shutil
import subprocess

import numpy as np
import pytest

from services import kinetic, roto
from services.rendering import _render_captions, caption_rows, caption_words, is_duo, tamil_safe_style, transform_text
from test_export_styles import H, W, caption, clip, frame, near

# The template as it was until December 2026. Projects keep the style they were saved with, so it has to go on working.
SAVED = {
    "renderer": 'dom',
    "fontWeight": 400,
    "fontSize": 28,
    "xPercent": 50,
    "yPercent": 74,
    "position": 'custom',
    "color": '#ffffff',
    "backgroundColor": 'transparent',
    "strokeColor": '#000000',
    "shadowColor": '#000000',
    "mixBlendMode": 'normal',
    "flipH": False,
    "italic": False,
    "borderStyle": 1,
    "textTransform": 'capitalize',
    "letterSpacing": -0.5,
    "lineHeight": 1,
    "maxWordsPerLine": 3,
    "highlightMode": 'color',
    "highlightBg": '#facc15',
    "highlightTextColor": '#0b0b0b',
    "karaoke": False,
    "activeScale": 1,
    "bgPadding": 0,
    "bgRadius": 0,
    "transition": 'Fade In + Slide Up',
    "accentFontFamily": 'Playfair Display',
    "accentItalic": True,
    "accentScale": 1.5,
    "captionLayout": 'duo',
    "duoPull": 0.5,
    "fontFamily": 'Impact',
    "highlightColor": '#b6ff48',
    "strokeWidth": 0,
    "shadowType": 'cinematic',
    "shadowBlur": 5,
    "shadowOpacity": 0.85,
    "shadowDistance": 2,
}

FRONT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend"))
SCRIPT = """
import { readFileSync } from 'fs';
let src = readFileSync('src/lib/captionStyle.js', 'utf8')
  .replace(/import \\{ NEGATIVE_DEFAULTS \\}[^\\n]*/, 'const NEGATIVE_DEFAULTS = {};')
  .replace(/import fontLibrary[^\\n]*/, 'const fontLibrary = ' + readFileSync('src/lib/fontLibrary.json', 'utf8') + ';');
const m = await import('data:text/javascript;base64,' + Buffer.from(src).toString('base64'));
const { cases, saved } = JSON.parse(readFileSync(0, 'utf8'));
const style = saved;
const rows = cases.map(([text, keys, per]) => m.captionRows(text.split(' '), { ...style, maxWordsPerLine: per }, keys)
  .map((r) => [r.words.map((w) => m.applyTextTransform(w, 'capitalize')), r.first, r.lower]));
console.log(JSON.stringify({ style, rows, now: m.templateToStyle(m.TEMPLATE_PRESETS.find((t) => t.name === 'Ameens Style')) }));
"""
CASES = [["vanakkam", [], 3], ["battery health", [], 3], ["namma store la pathingana", [], 3], ["idhu romba nalla da", [], 3],
         ["romba nalla solluvaanga", ["nalla"], 3], ["don't buy 8GB RAM", ["8gb"], 3], ["one two three four five six", ["two"], 3],
         ["namma store la da", [], 1], ["ரொம்ப நல்ல வீடியோ", [], 3], ["\"idhu\" super!", ["super"], 2]]


@pytest.fixture(scope="module")
def browser():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    out = subprocess.run(["node", "--input-type=module", "-e", SCRIPT], cwd=FRONT, input=json.dumps({"cases": CASES, "saved": SAVED}), capture_output=True,
                         text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


def test_player_and_export_split_captions_the_same_way(browser):
    for (text, keys, per), want in zip(CASES, browser["rows"]):
        style = {**browser["style"], "maxWordsPerLine": per}
        words = caption_words({"translated_text": text}, style)
        got = [[[w["text"] for w in row], first, lower] for row, first, lower in caption_rows(words, style, keys)]
        assert got == want, text
        assert [w for row, *_ in got for w in row] == [w["text"] for w in words]  # nothing lost, nothing moved
        assert [low for *_, low in got].count(True) == 1 and got[-1][2]


def test_highlighted_word_opens_the_lime_line(browser):
    rows = [[w for w in r[0]] for r in browser["rows"][4]]
    assert rows == [["Romba"], ["Nalla", "Solluvaanga"]]


def test_white_over_lime_and_nothing_else(tmp_path, browser):
    img = frame(_render_captions(clip(tmp_path / "v.mp4", "0x202020"), caption("battery health"), {**browser["style"], "transition": "None"}, str(tmp_path)))
    white, lime = near(img, (255, 255, 255)), near(img, (182, 255, 72))
    assert white.sum() > 300 and lime.sum() > 600
    (wy, wx), (ly, lx) = np.nonzero(white), np.nonzero(lime)
    assert wy.min() < ly.min() < wy.max() < ly.max()  # the lime line starts before the white one ends: tucked under it
    assert abs((lx.min() + lx.max()) / 2 - W / 2) < 8 and abs((wx.min() + wx.max()) / 2 - W / 2) < 8
    assert abs((wy.min() + ly.max()) / 2 - 0.74 * H) < 0.03 * H


def test_long_caption_stays_inside_the_frame(tmp_path, browser):
    img = frame(_render_captions(clip(tmp_path / "v.mp4", "0x202020"), caption("ungalukku therinjirukkanum kandippaaga sollikuduppaanga"),
                                 {**browser["style"], "transition": "None"}, str(tmp_path)))
    xs = np.nonzero(near(img, (182, 255, 72)) | near(img, (255, 255, 255)))[1]
    assert xs.min() > W * 0.05 and xs.max() < W * 0.95


def test_tamil_roto_and_blends_keep_working(browser):
    tamil = tamil_safe_style(browser["style"], caption("ரொம்ப நல்ல வீடியோ"))
    assert is_duo(tamil) and tamil["fontFamily"] == "Anek Tamil" and tamil["duoPull"] < browser["style"]["duoPull"]
    assert not is_duo(roto.hero_style(browser["style"])) and not is_duo({**browser["style"], "mixBlendMode": "difference"})


def test_the_template_splits_captions_like_the_saved_ones(browser):
    for (text, keys, per), want in zip(CASES, browser["rows"]):
        style = {**browser["now"], "maxWordsPerLine": per}
        rows = kinetic.layout(caption_words({"translated_text": text}, {**style, "textTransform": "none"}), style, 20.0, keys)[0]
        assert rows[-1]["role"] == "small" and rows[-1]["first"] == want[-1][1], text
        assert [t for r in rows for t in r["texts"]] == [w for row, *_ in want for w in row]


def test_the_template_is_white_over_lime(tmp_path, browser):
    assert kinetic.is_kinetic(browser["now"])
    img = frame(_render_captions(clip(tmp_path / "v.mp4", "0x202020"), caption("battery health"), {**browser["now"], "reveal": "together", "motion": "none", "bevel": 0}, str(tmp_path)))
    white, lime = near(img, (255, 255, 255)), (img[..., 1] > 170) & (img[..., 2] < 110)
    assert white.sum() > 300 and lime.sum() > 600
    (wy, wx), (ly, lx) = np.nonzero(white), np.nonzero(lime)
    assert wy.min() < ly.min() < wy.max() < ly.max()
    assert abs((lx.min() + lx.max()) / 2 - W / 2) < 8 and abs((wx.min() + wx.max()) / 2 - W / 2) < 8


def test_tamil_letters_keep_their_room_in_the_template(browser):
    tamil = tamil_safe_style(browser["now"], caption("ரொம்ப நல்ல வீடியோ"))
    assert tamil["fontFamily"] == "Anek Tamil" and tamil["heroGap"] > 0 > browser["now"]["heroGap"]
    assert not kinetic.is_kinetic(roto.hero_style(browser["now"]))


def test_capitals_only_touch_the_first_letter():
    assert transform_text("don't buy 8GB macBook", "capitalize") == "Don't Buy 8GB MacBook"
