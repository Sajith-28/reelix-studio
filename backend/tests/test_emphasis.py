"""
"Emphasize": the words the editor chooses wear the special style of the template, whichever that is (a second font, one huge word, the
line below, a box, a colour), exactly as the template gives it to a word by itself. The page and the export agree on who is special.
"""

import json
import shutil
import subprocess

import numpy as np
import pytest

from services import captions, kinetic, rendering
from test_own_words import black  # noqa: F401  (the fixture)
from test_two_line_captions import FRONT, SCRIPT

SAID = ("friends", "namma", "store-ku", "mohan")
LOAD = SCRIPT.split("const { cases, saved }")[0] + """
const kin = readFileSync('src/lib/kinetic.js', 'utf8').replace(/from '\\.\\/captionStyle'/, "from '" + 'data:text/javascript;base64,' + Buffer.from(src).toString('base64') + "'");
const k = await import('data:text/javascript;base64,' + Buffer.from(kin).toString('base64'));
"""


def node(code, given=None):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    done = subprocess.run(["node", "--input-type=module", "-e", LOAD + code], cwd=FRONT, input=json.dumps(given), capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr[-900:]
    return json.loads(done.stdout)


@pytest.fixture(scope="module")
def templates():
    return {t["name"]: t for t in node("console.log(JSON.stringify(m.TEMPLATE_PRESETS));")}


def caption(chosen=None, keywords=()):
    """`chosen`: numbers of the words that were emphasised; None: the automatic highlight."""
    words = [{"word": w, "start": i * 0.02, "end": (i + 1) * 0.02, **({"em": True} if i in (chosen or ()) else {})} for i, w in enumerate(SAID)]
    return {"id": 1, "start": 0, "end": 0.5, "translated_text": " ".join(SAID), "words": words, "keywords": list(keywords), **({"chosen": True} if chosen is not None else {})}


def picture(black, tmp_path, style, card):  # noqa: F811
    still = {**style, "transition": "None", "motion": "none", "karaoke": False, "yPercent": 50, "xPercent": 50}
    out = rendering._render_captions(black, [card], still, str(tmp_path))
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.4", "-i", out, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(960, 540, 3).astype(int)


def test_the_page_and_the_export_agree_on_who_is_special(templates):
    cards = [caption(None, ["store-ku"]), caption([1]), caption([1, 2]), caption([2, 3]), caption([0, 3]), caption([])]
    names = [n for n, t in templates.items() if t.get("kinetic")]
    page = node("""const { cards, names } = JSON.parse(readFileSync(0, 'utf8'));
        console.log(JSON.stringify(names.map((n) => { const t = m.TEMPLATE_PRESETS.find((x) => x.name === n); return cards.map((c) => [[...k.picksOf(c.words, t, m.keysOf(c))], k.heroIndex(c.words, m.keysOf(c)), m.plainEmphasis(t)]); })));""", {"cards": cards, "names": names})
    assert len(names) > 25
    for name, rows in zip(names, page):
        for card, (picks, hero, colour) in zip(cards, rows):
            words, keys = rendering.caption_words(card, templates[name]), rendering.keys_of(card)
            assert sorted(kinetic.picks_of(words, templates[name], keys)) == sorted(picks) and kinetic.hero_index(words, keys) == hero, name
            assert rendering.plain_emphasis(templates[name]) == colour, name


def kinds(templates, layout):
    return [t for t in templates.values() if t.get("kinetic") and t.get("kineticLayout") == layout]


def test_a_chosen_word_looks_just_like_the_one_the_template_picks(black, tmp_path, templates):  # noqa: F811
    for layout, word in (("mix", 1), ("mix", 2), ("hero", 1)):
        for t in kinds(templates, layout):
            by_itself, chosen = (picture(black, tmp_path, t, c) for c in (caption(None, [SAID[word]]), caption([word])))
            assert np.abs(by_itself - chosen).max() <= 6, (t["name"], word)
    for t in kinds(templates, "duo"):
        by_itself, chosen = (picture(black, tmp_path, t, c) for c in (caption(None, ["mohan"]), caption([3])))
        assert np.abs(by_itself - chosen).max() <= 6, t["name"]


def test_two_words_can_be_special_and_none_as_well(black, tmp_path, templates):  # noqa: F811
    for t in (*kinds(templates, "mix"), *kinds(templates, "duo")):
        rows = {n: kinetic.layout(rendering.caption_words(c, t), t, 12, rendering.keys_of(c))[0] for n, c in (("two", caption([1, 2])), ("none", caption([])))}
        small = {n: [r["first"] + i for r in v for i, s in enumerate(r["small"]) if s] for n, v in rows.items()}
        assert small == {"two": [1, 2], "none": []}, t["name"]
        faces = {f["path"] for r in rows["two"] for f, s in zip(r["faces"], r["small"]) if s}
        assert faces == {kinetic.face_of(t, "small")["path"]}, t["name"]  # both in the second font of the template


def test_every_template_shows_a_chosen_word(black, tmp_path, templates):  # noqa: F811
    for name, t in list(templates.items())[::2]:
        if t.get("renderer") == "negative" or (t.get("mixBlendMode") or "normal") != "normal" or t.get("kineticLayout") == "one":
            continue
        none, one = (picture(black, tmp_path, t, c) for c in (caption([]), caption([1])))
        assert (np.abs(none - one).max(axis=2) > 60).sum() > 150, name


def test_the_choice_survives_grouping_and_retyping():
    cards = captions.regroup([{**caption([1]), "words": caption([1])["words"]}])
    assert [w["word"] for c in cards for w in c["words"] if w.get("em")] == ["namma"] and all(c.get("chosen") for c in cards)
