"""Looks for the titles of a client edit: other fonts and colours, the same words, places and timing; the client's own look stays the default."""

import numpy as np
import pytest

from services import clients, compositor, studio, title_looks

W, H = 270, 480
PAIR = {"id": "a", "type": "pair", "top": "Namma Store", "bottom": "Nishanth Bro", "start": 0.0, "end": 2.4}
TITLES = [PAIR, {"id": "b", "type": "model", "text": "M1 Max", "start": 0.0, "end": 2.4}, {"id": "c", "type": "accent", "bottom": "M Series", "start": 0.0, "end": 2.4},
          {"id": "d", "type": "best", "top": "Best", "bottom": "Laptop", "start": 0.0, "end": 2.4}, {"id": "e", "type": "price", "top": "10K", "bottom": "Increase", "start": 0.0, "end": 2.4},
          {"id": "f", "type": "specs", "lines": [{"text": "16GB RAM", "at": 0.0}, {"text": "1 TB SSD", "at": 0.2}], "start": 0.0, "end": 2.4}]


@pytest.fixture
def pack(tmp_path):
    d = tmp_path / "demo"
    d.mkdir()
    return {"id": "demo", "name": "Demo", "path": str(d), "handles": {"follow": "F", "followed": "F"}, "options": {}}


def draw(pack, e, t=1.5, **options):
    st = compositor.Studio(pack, {"spec_style": "gold", **options}, W, H, 30.0, 5.0)
    f = np.full((H, W, 3), 110, np.uint8)
    st.title(f, e, t)
    return f.astype(int), st


def test_the_own_look_is_the_default():
    assert next(iter(title_looks.LOOKS)) == title_looks.OWN and title_looks.LOOKS[title_looks.OWN] is None
    assert title_looks.chosen({}, {}) == title_looks.chosen({"look": "nonsense"}, {"look": None}) == title_looks.OWN
    assert title_looks.chosen({}, {"look": "gold"}) == "gold" and title_looks.chosen({"look": "neon"}, {"look": "gold"}) == "neon"
    assert title_looks.chosen({"look": title_looks.OWN}, {"look": "gold"}) == title_looks.OWN  # one title can keep the client's look


def test_every_font_of_every_look_exists(pack):
    for name, look in title_looks.LOOKS.items():
        for kind in ("lead", "accent", "tech"):
            assert not look or clients.font_file(pack, look[kind]), (name, kind)


@pytest.mark.parametrize("name", [n for n in title_looks.LOOKS if n != title_looks.OWN])
def test_a_look_changes_every_title_and_keeps_it_in_the_frame(pack, name):
    for e in TITLES:
        own, _ = draw(pack, e)
        new, st = draw(pack, e, look=name)
        # the client's own styles are looks as well: each leaves the kind of title it comes from as it is
        assert (np.abs(own - new) > 40).any() or (name, e["type"]) in {("lime", "pair"), ("lime", "accent"), ("yellow", "model"), ("goldspec", "best")}, e["type"]
        x0, y0, x1, y1 = st.boxes[e["id"]]
        assert x0 > 0.01 and x1 < 0.99 and 0.3 < y0 < y1 < 0.99, (e["type"], st.boxes[e["id"]])


def test_the_styles_of_the_own_look_can_be_worn_by_any_title(pack):
    """The slanted yellow of "M1 Max" was only there for model names; now it is in the list."""
    for name, e, most in (("yellow", TITLES[1], 0.012), ("lime", PAIR, 0.012), ("goldspec", TITLES[3], 0.05)):  # gold stands a little closer
        own, _ = draw(pack, e)
        same, _ = draw(pack, e, look=name)
        assert (np.abs(own - same).max(axis=2) > 24).mean() < most, name
    f, st = draw(pack, PAIR, look="yellow")
    x0, y0, x1, y1 = (int(v * s) for v, s in zip(st.boxes["a/bottom"], (W, H, W, H)))
    part = f[y0:y1, x0:x1]
    assert ((part[..., 2] > 220) & (part[..., 1] > 160) & (part[..., 0] < 120)).mean() > 0.15  # yellow letters (BGR)


def test_one_title_can_differ_from_the_rest(pack):
    gold, _ = draw(pack, PAIR, look="gold")
    alone, _ = draw(pack, {**PAIR, "look": "gold"})
    assert np.array_equal(gold, alone)


def test_a_font_the_user_picked_wins(pack):
    e = {**PAIR, "parts": {"bottom": {"font": "Caveat:700"}}}
    assert (draw(pack, e, look="gold")[0] != draw(pack, PAIR, look="gold")[0]).any()
    assert np.array_equal(draw(pack, e, look="gold")[0][: int(0.68 * H)], draw(pack, PAIR, look="gold")[0][: int(0.68 * H)])


@pytest.mark.parametrize("name", ["ameen", "poster", "neon", "gold"])
def test_words_drawn_apart_look_like_the_line(pack, name):
    for t in (0.3, 1.5):
        whole, _ = draw(pack, PAIR, t, look=name)
        apart, _ = draw(pack, {**PAIR, "split": ["top", "bottom"]}, t, look=name)
        assert (np.abs(whole - apart).max(axis=2) > 24).mean() < 0.004


def test_the_plan_keeps_the_look():
    from services import roughcut
    words = [{"word": "hi", "start": 0.2, "end": 0.6}, {"word": "bro", "start": 0.7, "end": 1.1}]
    tmap = roughcut.TimeMap([(0, 90)], 30.0)
    out = studio.timed([{"id": "a", "type": "pair", "top": "Hi", "bottom": "Bro", "w0": 0, "w1": 1, "enabled": True, "look": "neon"}], words, tmap)
    assert [e["look"] for e in out] == ["neon"]
