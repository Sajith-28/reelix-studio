"""Kinetic captions: words arrive when they are spoken, gradients run through the letters, and page and export share the same numbers."""

import json
import os
import re
import subprocess

import numpy as np
import pytest

from services import kinetic, rendering

W, H = 540, 960
HERE = os.path.dirname(__file__)
PAGE = open(os.path.join(HERE, "..", "..", "frontend", "src", "lib", "kinetic.js"), encoding="utf-8").read()
BASE = {"kinetic": True, "fontFamily": "Anton", "fontWeight": 400, "fontSize": 30, "color": "#ffffff", "highlightColor": "#ff0000", "strokeWidth": 0, "shadowType": "none", "maxWordsPerLine": 3,
        "textTransform": "uppercase", "transition": "None", "xPercent": 50, "yPercent": 50, "lineHeight": 1.05, "activeScale": 1, "reveal": "word", "motion": "none", "emphasis": "none"}
WORDS = [("Romba", 0.0), ("nalla", 0.4), ("irukku", 0.8)]


def caption(**extra):
    return {"id": 1, "start": 0.0, "end": 1.2, "translated_text": "Romba nalla irukku", "words": [{"word": w, "start": s, "end": s + 0.3} for w, s in WORDS], "keywords": [], **extra}


@pytest.fixture(scope="module")
def black(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("kin") / "black.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r=20:d=1.2", "-pix_fmt", "yuv420p", path], check=True)
    return path


def film(black, tmp_path, style, cap=None):
    out = rendering._render_captions(black, [cap or caption()], {**BASE, **style}, str(tmp_path))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", out, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3).astype(int)


def test_the_page_uses_the_same_numbers():
    table = re.search(r"export const MOTIONS = \{(.*?)\n\};", PAGE, re.S)[1]
    page = {name: json.loads(keys) for name, keys in re.findall(r"(\w+): (\[\[.*?\]\]),?", table)}
    assert page == kinetic.MOTIONS
    for name, value in (("RAMP", kinetic.RAMP), ("GAP", kinetic.GAP), ("EXIT", kinetic.EXIT), ("BLOCK_STEPS", kinetic.BLOCK_STEPS)):
        assert float(re.search(rf"export const {name} = ([\d.]+)", PAGE)[1]) == value


def test_every_motion_ends_at_rest():
    for keys in kinetic.MOTIONS.values():
        assert keys[-1][1:] == [1, 0, 0, 1, 0]
        assert [k[0] for k in keys] == sorted({k[0] for k in keys})


def test_words_arrive_as_they_are_spoken(black, tmp_path):
    frames = film(black, tmp_path, {})
    ink = [(frames[i].max(2) > 120).sum() for i in (4, 12, 20)]  # 0.2, 0.6 and 1.0 s
    assert 0 < ink[0] < ink[1] < ink[2]
    together = film(black, tmp_path, {"reveal": "together"})
    assert abs((together[4].max(2) > 120).sum() - ink[2]) < 40


def test_a_word_stays_where_it_is_when_the_next_one_comes(black, tmp_path):
    frames = film(black, tmp_path, {})
    first = np.nonzero((frames[4].max(2) > 120).any(0))[0]
    assert (np.abs(frames[20][:, first.min():first.max() + 1] - frames[4][:, first.min():first.max() + 1]) > 60).sum() < 30


@pytest.mark.parametrize("way", ["y", "x"])
def test_gradient(black, tmp_path, way):
    frame = film(black, tmp_path, {"color": "#ff0000", "color2": "#0000ff", "gradientDir": way, "reveal": "together"})[10]
    y, x = np.nonzero(frame.max(2) > 150)
    along = y if way == "y" else x
    low, high = along < np.percentile(along, 8), along > np.percentile(along, 92)
    start, end = frame[y[low], x[low]].mean(0), frame[y[high], x[high]].mean(0)
    assert start[0] > start[2] + 80 and end[2] > end[0] + 80


def test_one_word_at_a_time(black, tmp_path):
    frames = film(black, tmp_path, {"kineticLayout": "one"})
    for i in (4, 12, 20):
        x = np.nonzero((frames[i].max(2) > 120).any(0))[0]
        assert abs((x.min() + x.max()) / 2 - W / 2) < 5
    assert (np.abs(frames[4] - frames[12]) > 80).any()


def test_the_huge_word_is_the_longest_or_the_highlighted_one():
    words = [{"text": w} for w in ("Best", "price", "laptop", "la")]
    assert kinetic.hero_index(words, []) == 2
    assert kinetic.hero_index(words, ["price"]) == 1
    rows, _, wide = kinetic.layout(words, {**BASE, "kineticLayout": "hero", "heroScale": 9}, 8.0)
    assert [r["role"] for r in rows] == ["small", "hero", "small"]
    assert max(rows, key=lambda r: r["scale"])["words"] == [words[2]]
    assert wide <= 8.0 + 1e-6


@pytest.mark.parametrize("kind", ["rows", "one", "hero"])
def test_nothing_is_wider_than_the_frame(kind):
    words = [{"text": w} for w in ("Extraordinarily", "loooooooooong", "conversationalists", "here")]
    rows, high, wide = kinetic.layout(words, {**BASE, "kineticLayout": kind}, 7.0)
    assert wide <= 7.0 + 1e-6 and min(r["y"] for r in rows) >= 0 and high >= max(r["y"] + r["h"] for r in rows) - 1e-6


def test_rows_are_balanced():
    assert kinetic.balanced([1, 1, 1, 1], 3) == [2, 2]  # never one lonely word under three others
    assert kinetic.balanced([1, 1, 1], 3) == [3]
    assert kinetic.balanced([5, 1, 1], 2) == [1, 2]
    assert kinetic.balanced([1] * 13, 3) == [3, 3, 3, 3, 1]


def test_the_rows_of_a_stack_are_equally_wide():
    rows, _, _ = kinetic.layout([{"text": w} for w in ("best", "price", "in", "town")], {**BASE, "kineticLayout": "stack", "maxWordsPerLine": 2, "heroScale": 3}, 9.0)
    assert len(rows) == 2 and rows[0]["width"] * rows[0]["scale"] == pytest.approx(rows[1]["width"] * rows[1]["scale"])


def test_the_small_line_keeps_its_distance_whatever_the_font():
    for font in ("Anton", "Playfair Display", "Archivo Expanded"):
        style = {**BASE, "kineticLayout": "hero", "fontFamily": font, "textTransform": "none", "accentFontFamily": "Montserrat", "heroGap": 0.3}
        rows, _, _ = kinetic.layout([{"text": "now"}, {"text": "sooner"}, {"text": "ok"}], style, 8.0)
        small, hero, after = rows
        foot = small["y"] + small["base"] * small["scale"]
        assert hero["y"] + (hero["base"] - hero["up"]) * hero["scale"] - foot == pytest.approx(0.3, abs=1e-6)
        assert after["y"] + (after["base"] - after["up"]) * after["scale"] - hero["y"] - (hero["base"] + hero["down"]) * hero["scale"] == pytest.approx(0.3, abs=1e-6)


def test_words_of_a_mix_stand_on_one_line():
    style = {**BASE, "kineticLayout": "mix", "accentFontFamily": "Instrument Serif", "accentItalic": True, "accentScale": 1.4}
    row = kinetic.layout([{"text": w} for w in ("so", "beautiful", "now")], style, 20.0)[0][0]
    assert row["small"] == [False, True, False] and row["sizes"] == [1.0, 1.4, 1.0]
    lines = [top + (style["lineHeight"] / 2 + kinetic._middle(f["path"])) * s for top, f, s in zip(row["tops"], row["faces"], row["sizes"])]
    assert max(lines) - min(lines) < 1e-9


def test_the_last_words_of_a_duo_go_below_and_overlap():
    style = {**BASE, "kineticLayout": "duo", "accentFontFamily": "Playfair Display", "accentItalic": True, "accentWeight": 900, "accentScale": 1.4, "heroGap": -0.15}
    rows, high, _ = kinetic.layout([{"text": w} for w in ("best", "price", "here")], style, 20.0)
    upper, lower = rows
    assert [w["text"] for w in lower["words"]] == ["here"] and all(lower["small"]) and not any(upper["small"])
    assert upper["y"] + upper["base"] > lower["y"] + (lower["base"] - lower["up"]) * lower["scale"] > upper["y"]
    only = kinetic.layout([{"text": "here"}], style, 20.0)[0]
    assert len(only) == 1 and only[0]["y"] == 0


def test_the_underline_grows_under_the_spoken_word(black, tmp_path):
    frames = film(black, tmp_path, {"highlightMode": "underline", "highlightBg": "#00ff00", "reveal": "together", "maxWordsPerLine": 3})

    def bar(i):
        green = (frames[i][..., 1] > 150) & (frames[i][..., 0] < 90)
        x = np.nonzero(green.any(0))[0]
        return (x.min(), x.max()) if len(x) else None
    first, second = bar(5), bar(13)
    assert first and second and first[1] < second[0]


def test_every_template_can_be_exported():
    source = open(os.path.join(HERE, "..", "..", "frontend", "src", "lib", "captionStyle.js"), encoding="utf-8").read()
    motions, layouts = set(re.findall(r"^    motion: '(\w+)'", source, re.M)), set(re.findall(r"^    kineticLayout: '(\w+)'", source, re.M))
    assert motions <= set(kinetic.MOTIONS) and layouts <= {"rows", "one", "hero", "stack", "mix", "duo"}
    families = set(re.findall(r"^    (?:accentF|f)ontFamily: '([^']+)'", source, re.M))
    for family in families - {"Impact"}:  # Impact belongs to Windows; elsewhere Anton takes its place
        assert kinetic.resolve_face(family, 800)["family"] == family, family


def test_a_colour_the_user_picks_beats_the_steps_of_the_template():
    style = {"highlightColor": "#ffffff", "highlightColor2": "#000000", "highlightSteps": ["#ffffff", "#ff0000", "#000000"]}
    assert len(kinetic.highlight_steps(style)) == 3
    assert kinetic.highlight_steps({**style, "highlightColor": "#00ff00"}) == ["#00ff00", "#000000"]


def test_a_caption_fades_out(black, tmp_path):
    # frame 23 is shown at 1.15 s, a third of the way before the end of the fade
    frames = film(black, tmp_path, {"exit": True, "reveal": "together"}, caption(end=1.15 + kinetic.EXIT / 3))
    assert 0 < frames[23].max() < 160 < frames[18].max()


def test_words_without_times_are_spread_over_the_caption():
    assert kinetic.word_times([{"text": "a"}, {"text": "b"}], 2.0, 4.0) == [(2.0, 3.0), (3.0, 4.0)]
    late = kinetic.word_times([{"text": "a", "start": 9.0}, {"text": "b", "start": 1.0}], 2.0, 4.0)
    assert all(2.0 <= a <= b <= 4.0 for a, b in late)


def test_a_moved_word_moves_alone(black, tmp_path):
    cap = caption()
    cap["words"][1]["look"] = {"dx": 0.0, "dy": 0.2, "size": 1.0, "rot": 0.0}
    before, after = film(black, tmp_path, {})[20], film(black, tmp_path, {}, cap)[20]
    strip = lambda f: np.nonzero((f.max(2) > 120).any(1))[0]  # noqa: E731
    assert strip(after).max() - strip(before).max() == pytest.approx(0.2 * H, abs=3)
    lower = after[strip(before).max() + 5:]
    x = np.nonzero((lower.max(2) > 120).any(0))[0]
    assert (np.abs(after[:strip(before).max() + 1, :x.min() - 8] - before[:strip(before).max() + 1, :x.min() - 8]) > 60).sum() < 20


def test_braces_in_a_word_do_no_harm(black, tmp_path):
    cap = caption(words=[{"word": "{\\fs200}Hi\\N", "start": 0.0, "end": 1.0}])
    y = np.nonzero((film(black, tmp_path, {}, cap)[10].max(2) > 120).any(1))[0]
    assert y.max() - y.min() < 80


def test_other_styles_do_not_come_here():
    assert not kinetic.is_kinetic({})
    assert not kinetic.is_kinetic({"kinetic": True, "renderer": "negative"})
    assert not kinetic.is_kinetic({"kinetic": True, "mixBlendMode": "difference"})
