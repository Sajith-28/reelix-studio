"""A word that the editor emphasised stands out in every template, alone, and the page and the export agree on how."""

import json
import os
import shutil
import subprocess

import numpy as np
import pytest

from services import rendering
from test_own_words import BASE, black  # noqa: F401  (the fixture)
from test_two_line_captions import FRONT, SCRIPT


def templates():
    """[[template, emphasisOf(template)]] from the page's own code."""
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    code = SCRIPT.split("const { cases, saved }")[0] + "console.log(JSON.stringify(m.TEMPLATE_PRESETS.map((t) => [t, m.emphasisOf(t)])));"
    done = subprocess.run(["node", "--input-type=module", "-e", code], cwd=FRONT, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr[-800:]
    return json.loads(done.stdout)


def picture(black, tmp_path, style, look=None):  # noqa: F811
    words = [{"word": w, "start": 0.0, "end": 0.5} for w in ("romba", "nalla", "irukku")]
    if look:
        words[1]["look"] = look
    out = rendering._render_captions(black, [{"id": 1, "start": 0, "end": 0.5, "translated_text": "romba nalla irukku", "words": words, "keywords": []}], {**BASE, **style}, str(tmp_path))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.2", "-i", out, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(960, 540, 3)


def test_both_sides_agree_in_every_template():
    rows = templates()
    assert len(rows) > 60
    for style, page in rows:
        here = rendering.emphasis_of(style)
        assert {"box": here["box"], "under": here["under"], "colour": here["colour"], "glow": here["glow"], "glowSize": here["glow_size"], "grow": here["grow"]} == page, style["name"]
        if not here["box"]:
            assert rendering._apart(here["colour"], style.get("color") or "#ffffff") > 95, style["name"]  # it can be told from the others


STYLES = {
    "colour": {"highlightMode": "color", "highlightColor": "#facc15"}, "nothing to highlight with": {"highlightMode": "none", "highlightColor": "#ffffff"}, "box": {"highlightMode": "box", "highlightBg": "#c8ff2e"},
    "underline": {"highlightMode": "underline", "highlightColor": "#ff3d7f"}, "kinetic": {"kinetic": True, "kineticLayout": "rows", "motion": "none", "highlightColor": "#a45bff", "glowSize": 14},
    "kinetic box": {"kinetic": True, "kineticLayout": "rows", "motion": "none", "highlightMode": "box", "highlightBg": "#ffb02e"},
}


@pytest.mark.parametrize("name", STYLES)
def test_one_word_stands_out_and_the_others_stay(black, tmp_path, name):  # noqa: F811
    style = {"fontFamily": "Anton", "fontSize": 30, "color": "#ffffff", "karaoke": False, "emphasis": "none", "transition": "None", "shadowType": "none", "strokeWidth": 0, "textTransform": "uppercase", "maxWordsPerLine": 5, **STYLES[name]}
    plain, strong = (picture(black, tmp_path, style, look).astype(int) for look in (None, {"em": True}))
    changed = np.abs(plain - strong).max(axis=2) > 90
    assert changed.sum() > 400
    # the first and the last word stand where they stood, a pixel more or less; between them something is now in colour
    ends = [np.flatnonzero((im.min(axis=2) > 175).any(axis=0))[[0, -1]] if name != "kinetic box" else np.flatnonzero((im.max(axis=2) > 175).any(axis=0))[[0, -1]] for im in (plain, strong)]
    assert np.abs(ends[0] - ends[1]).max() <= 1, ends
    seen = strong[changed]
    assert (seen.max(axis=1) - seen.min(axis=1)).max() > 90


@pytest.mark.parametrize("layout", ["rows", "hero", "one", "duo", "mix"])
def test_every_layout_with_several_lines_can_be_exported(black, tmp_path, layout):  # noqa: F811
    style = {"fontFamily": "Anton", "fontSize": 30, "color": "#ffffff", "kinetic": True, "kineticLayout": layout, "motion": "none", "transition": "None", "maxWordsPerLine": 1, "highlightColor": "#facc15"}
    both = [picture(black, tmp_path, style, look).astype(int) for look in (None, {"em": True})]
    assert both[1].max() > 200 and (layout == "one" or np.abs(both[0] - both[1]).max() > 90)  # there the word is not on screen yet
