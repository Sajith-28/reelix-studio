"""The "Ameens Style" preset: rows, fonts and colours of a two-line caption, and the same rows in the browser code."""

import json
import os
import shutil
import subprocess

import numpy as np
import pytest

from services import roto
from services.rendering import _render_captions, caption_rows, caption_words, is_duo, tamil_safe_style, transform_text
from test_export_styles import H, W, caption, clip, frame, near

FRONT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend"))
SCRIPT = """
import { readFileSync } from 'fs';
let src = readFileSync('src/lib/captionStyle.js', 'utf8')
  .replace(/import \\{ NEGATIVE_DEFAULTS \\}[^\\n]*/, 'const NEGATIVE_DEFAULTS = {};')
  .replace(/import fontLibrary[^\\n]*/, 'const fontLibrary = ' + readFileSync('src/lib/fontLibrary.json', 'utf8') + ';');
const m = await import('data:text/javascript;base64,' + Buffer.from(src).toString('base64'));
const cases = JSON.parse(readFileSync(0, 'utf8'));
const style = m.TEMPLATE_PRESETS.find((t) => t.name === 'Ameens Style');
const rows = cases.map(([text, keys, per]) => m.captionRows(text.split(' '), { ...style, maxWordsPerLine: per }, keys)
  .map((r) => [r.words.map((w) => m.applyTextTransform(w, 'capitalize')), r.first, r.lower]));
console.log(JSON.stringify({ style: m.templateToStyle(style), rows }));
"""
CASES = [["vanakkam", [], 3], ["battery health", [], 3], ["namma store la pathingana", [], 3], ["idhu romba nalla da", [], 3],
         ["romba nalla solluvaanga", ["nalla"], 3], ["don't buy 8GB RAM", ["8gb"], 3], ["one two three four five six", ["two"], 3],
         ["namma store la da", [], 1], ["ரொம்ப நல்ல வீடியோ", [], 3], ["\"idhu\" super!", ["super"], 2]]


@pytest.fixture(scope="module")
def browser():
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    out = subprocess.run(["node", "--input-type=module", "-e", SCRIPT], cwd=FRONT, input=json.dumps(CASES), capture_output=True,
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


def test_capitals_only_touch_the_first_letter():
    assert transform_text("don't buy 8GB macBook", "capitalize") == "Don't Buy 8GB MacBook"
