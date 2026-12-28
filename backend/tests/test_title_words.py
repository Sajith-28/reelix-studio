"""Words of a client's title: the special style of their own title, and moving over to the line or title beside them."""

import json
import os
import shutil
import subprocess

import numpy as np
import pytest

from services import compositor, title_looks

LIB = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "src", "lib", "clientStage.js")).replace("\\", "/")
W, H = 270, 480


@pytest.fixture
def pack(tmp_path):
    d = tmp_path / "demo"
    d.mkdir()
    return {"id": "demo", "name": "Demo", "path": str(d), "handles": {"follow": "F", "followed": "F"}, "options": {}}


def draw(pack, e, **options):
    st = compositor.Studio(pack, {"spec_style": "gold", **options}, W, H, 30.0, 5.0)
    f = np.full((H, W, 3), 110, np.uint8)
    st.title(f, {"id": "a", "start": 0.0, "end": 2.4, **e}, 1.5)
    return f.astype(int), st.boxes


def js(expr, **data):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    code = f"import {{ readFileSync }} from 'node:fs'; import * as t from 'file:///{LIB.lstrip('/')}'; const d = JSON.parse(readFileSync(0, 'utf8')); console.log(JSON.stringify({expr}));"
    done = subprocess.run(["node", "--input-type=module", "-e", code], input=json.dumps(data), capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr[-700:]
    return json.loads(done.stdout)


def lime(f, box):
    x0, y0, x1, y1 = (int(v * s) for v, s in zip(box, (W, H, W, H)))
    g = f[y0:y1, x0:x1]
    return ((g[..., 1] - g[..., 0] > 90) & (g[..., 1] > 140)).mean()


PAIR = {"type": "pair", "top": "Namma Store Ku", "bottom": "", "split": ["top"]}


def test_an_emphasised_word_wears_the_lime_style_and_the_others_make_room(pack):
    plain, a = draw(pack, PAIR)
    f, b = draw(pack, {**PAIR, "parts": {"top.1": {"em": True}}})
    assert lime(plain, a["a/top.1"]) == 0 and lime(f, b["a/top.1"]) > 0.15
    assert lime(f, b["a/top.0"]) == lime(f, b["a/top.2"]) == 0
    assert b["a/top.0"][2] < b["a/top.1"][0] and b["a/top.1"][2] < b["a/top.2"][0]
    assert abs(b["a/top.0"][3] - a["a/top.0"][3]) < 0.006  # still on the same baseline


def test_nothing_changes_without_emphasis(pack):
    for e in (PAIR, {**PAIR, "bottom": "Nishanth Bro", "split": ["top", "bottom"]}, {"type": "model", "text": "M1 Max", "split": ["text"]}):
        key = next(iter(e["split"]))
        same = {"em": key == "text"}  # what the line is by itself
        assert (draw(pack, e)[0] == draw(pack, {**e, "parts": {f"{key}.0": same}})[0]).all()


@pytest.mark.parametrize("look", list(title_looks.LOOKS))
def test_every_style_shows_the_difference_and_stays_in_the_frame(pack, look):
    for e, key in ((PAIR, "top.1"), ({"type": "pair", "top": "Hi", "bottom": "Friends", "thin": True}, "top"), ({"type": "model", "text": "M1 Max", "split": ["text"]}, "text.1"),
                   ({"type": "accent", "bottom": "M Series", "split": ["bottom"]}, "bottom.0"), ({"type": "best", "top": "Best", "bottom": "Laptop"}, "bottom"),
                   ({"type": "price", "top": "10K", "bottom": "Increase"}, "top"), ({"type": "specs", "lines": [{"text": "16GB RAM", "at": 0.0}], "split": ["line0"]}, "line0.1")):
        line = key.split(".")[0]
        own = title_looks.special(e, line, look)
        assert own == js("t.isEmphasized(d.e, d.key, d.look)", e=e, key=key, look=look)
        f, boxes = draw(pack, {**e, "parts": {key: {"em": not own}}}, look=look)
        assert (np.abs(draw(pack, e, look=look)[0] - f) > 40).any(), (e["type"], key)
        x0, _, x1, _ = boxes["a"]
        assert x0 > 0 and x1 < 1, (e["type"], boxes["a"])


def test_a_very_long_line_shrinks(pack):
    _, boxes = draw(pack, {"type": "pair", "top": "Namma Storeukku Vandha Customer", "bottom": "", "split": ["top"], "parts": {f"top.{i}": {"em": True} for i in range(4)}})
    assert boxes["a"][0] > 0.03 and boxes["a"][2] < 0.97


def test_emphasise_and_back_leaves_no_trace():
    e = {**PAIR, "parts": {"top.1": {"font": "Anton:400", "size": 1.2}}}
    on = js("t.emphasize(d.e, ['top.0', 'top.1'], true, 'ameen')", e=e)
    assert on["parts"] == {"top.0": {"em": True}, "top.1": {"size": 1.2, "em": True}}
    assert js("t.emphasize(d.e, ['top.0', 'top.1'], false, 'ameen')", e={**e, **on})["parts"] == {"top.0": {}, "top.1": {"size": 1.2}}
    assert js("t.layersKey([d.a], {}) === t.layersKey([d.b], {})", a=e, b={**e, **on}) is False  # the lettering is drawn again


PLAN = [{"id": "e1", "type": "pair", "top": "Hi", "bottom": "Friends", "w0": 0, "w1": 1}, {"id": "p", "type": "media", "layout": "behind", "w0": 2, "w1": 2},
        {"id": "e2", "type": "pair", "top": "Namma Store Ku", "bottom": "Nishanth Bro", "split": ["top", "bottom"], "parts": {"top.2": {"em": True, "dx": 0.1}}, "w0": 2, "w1": 6},
        {"id": "e3", "type": "model", "text": "M1 Max", "w0": 20, "w1": 21}]
TIMES = [{"id": "e1", "start": 0.0, "end": 1.0}, {"id": "p", "start": 1.0, "end": 2.0}, {"id": "e2", "start": 1.0, "end": 3.5}, {"id": "e3", "start": 9.0, "end": 10.0}]


def move(id_, keys, way, plan=PLAN):
    return js("t.moveTitleWords(d.plan, d.times, d.id, d.keys, d.way, {})", plan=plan, times=TIMES, id=id_, keys=keys, way=way)


def title(got, id_):
    return next((e for e in got["plan"] if e["id"] == id_), None)


def test_words_go_to_the_other_line_of_their_title():
    got = move("e2", ["top.2", "top.1"], "forward")
    e = title(got, "e2")
    assert (e["top"], e["bottom"], got["id"], got["picked"]) == ("Namma", "Store Ku Nishanth Bro", "e2", ["bottom.0", "bottom.1"])
    assert "t0" not in e and not any(q.get("dx") or q.get("em") for q in e["parts"].values())  # on the lime line they are lime anyway
    back = title(move("e2", ["bottom.0"], "previous"), "e2")
    assert (back["top"], back["bottom"], back["split"]) == ("Namma Store Ku Nishanth", "Bro", ["top"]) and back["parts"]["top.2"]["em"] is True


def test_words_go_to_the_title_before_with_their_time():
    got = move("e2", ["top.0"], "previous")
    a, b = title(got, "e1"), title(got, "e2")
    assert (a["bottom"], b["top"], got["id"], got["picked"]) == ("Friends Namma", "Store Ku", "e1", ["bottom.1"])
    assert a["t1"] == pytest.approx(1.46) and b["t0"] == pytest.approx(1.5) and b["parts"]["top.1"]["em"] is True


def test_far_titles_keep_their_times_and_an_empty_one_goes():
    got = move("e2", ["bottom.1"], "forward")
    assert title(got, "e3")["text"] == "Bro M1 Max" and "t0" not in title(got, "e3") and "t1" not in title(got, "e2") and got["picked"] == ["text.0"]
    single = [PLAN[0], {"id": "e2", "type": "accent", "bottom": "Store", "w0": 2, "w1": 2}]
    got = move("e2", ["bottom"], "previous", single)
    assert [e["id"] for e in got["plan"]] == ["e1"] and got["plan"][0]["bottom"] == "Friends Store" and got["plan"][0]["t1"] == 3.5


def test_no_place_to_go():
    assert move("e1", ["top"], "previous") is None and move("e3", ["text"], "forward") is None
    assert move("e2", ["top.0", "bottom.0"], "forward") is None  # two lines at once


def test_an_emphasised_word_stands_clear_of_the_coloured_line(pack):
    """Lime on lime would melt together; white may keep touching the line under it."""
    two = {**PAIR, "bottom": "Nishanth Bro"}
    _, a = draw(pack, two)
    _, b = draw(pack, {**two, "parts": {"top.1": {"em": True}}})
    assert a["a/top.0"][3] > a["a/bottom"][1] and b["a/top.1"][3] < b["a/bottom"][1] + 0.004
    assert a["a/bottom"] == b["a/bottom"]


# ── the Captions tab: titles as cards ──

def card(expr, plan=PLAN, times=TIMES, **data):
    return js(expr, plan=plan, times=times, **data)


def test_cards_show_every_title_in_order_with_its_special_words():
    got = card("t.titleCards(d.plan, d.times, {})", plan=list(reversed(PLAN)))
    assert [(c["id"], c["no"], c["translated_text"], c["special"]) for c in got] == [
        ("e1", 1, "Hi\nFriends", [1]), ("e2", 2, "Namma Store Ku\nNishanth Bro", [2, 3, 4]), ("e3", 3, "M1 Max", [0, 1])]


def test_words_of_a_card_go_to_the_card_before_and_after():
    got = card("t.moveCardWords(d.plan, d.times, 'e2', [1], 'previous', {})")
    assert (title(got, "e1")["bottom"], title(got, "e2")["top"], got["picked"]) == ("Friends Namma Store", "Ku", ["bottom.2"])
    assert title(got, "e2")["parts"]["top"]["em"] is True and title(got, "e2")["bottom"] == "Nishanth Bro"
    got = card("t.moveCardWords(d.plan, d.times, 'e2', [2, 3], 'forward', {})")
    assert (title(got, "e2")["top"], title(got, "e2")["bottom"], title(got, "e3")["text"], got["picked"]) == ("Namma Store", "", "Ku Nishanth Bro M1 Max", ["text.0", "text.1"])
    assert card("t.moveCardWords(d.plan, d.times, 'e1', [0], 'previous', {})") is None


def test_an_empty_second_line_is_used_first():
    plan = [{"id": "e1", "type": "pair", "top": "Vandhu Irukaru", "bottom": "", "split": ["top"]}, PLAN[2]]
    got = card("t.moveCardWords(d.plan, d.times, 'e2', [0], 'previous', {})", plan=plan)
    assert (title(got, "e1")["top"], title(got, "e1")["bottom"], got["picked"]) == ("Vandhu Irukaru", "Namma", ["bottom"])


def test_two_titles_join_even_with_a_pause_between_them():
    plan = [{"id": "e1", "type": "pair", "top": "Best", "bottom": ""}, {"id": "e3", "type": "model", "text": "M1 Max"}]
    got = card("t.moveCardWords(d.plan, d.times, 'e3', [0, 1], 'previous', {}, true)", plan=plan)
    assert len(got["plan"]) == 1 and got["plan"][0]["bottom"] == "M1 Max" and got["plan"][0]["t1"] == 10.0


def test_typing_on_a_card():
    e = PLAN[2]
    typed = card("t.typeCard(d.e, d.v)", e=e, v="Namma Store Ku\nKaushik Bro ")
    assert (typed["top"], typed["bottom"], typed["parts"]) == ("Namma Store Ku", "Kaushik Bro ", e["parts"])
    moved = card("t.typeCard(d.e, d.v)", e=e, v="Namma Store\nKu Nishanth Bro")  # a word goes to the next row and keeps its look
    assert (moved["top"], moved["bottom"], moved["parts"]) == ("Namma Store", "Ku Nishanth Bro", {"bottom.0": {"em": True}})
    one = card("t.typeCard(d.e, d.v)", e={"id": "x", "type": "accent", "bottom": "M Series"}, v="M Series\nMac")
    assert one["bottom"] == "M Series Mac"


def test_a_title_splits_where_it_is_spoken(pack):
    a, b = card("t.splitTitle(d.e, d.times[2], 2.5, 'n1')", e=PLAN[2])
    assert (a["top"], a["bottom"], a["t0"], a["t1"]) == ("Namma Store Ku", "", 1.0, 2.5) and (b["id"], b["top"], b["bottom"], b["t1"]) == ("n1", "", "Nishanth Bro", 3.5)
    assert card("t.splitTitle(d.e, d.times[0], 0.5, 'n1')", e={"id": "x", "type": "accent", "bottom": "Super"}) is None


def test_a_wrong_name_is_replaced_and_keeps_its_look():
    e = {**PLAN[2], "parts": {"bottom.0": {"font": "Anton:400"}}}
    next_, n = card("t.replaceWords(d.e, ['nishanth'], ['Kaushik', 'Raj'], (w) => w.replace(/[.,]/g, ''))", e=e)
    assert n == 1 and next_["bottom"] == "Kaushik Raj Bro" and next_["parts"]["bottom.0"]["font"] == next_["parts"]["bottom.1"]["font"] == "Anton:400"


def test_the_gap_between_lines_can_be_chosen(pack):
    """Tight, normal, loose and airy, as for ordinary captions; the lower line stays where it is."""
    two = {**PAIR, "bottom": "Nishanth Bro"}
    tops = [draw(pack, {**two, "gap": g})[1] for g in (-0.008, None, 0.014, 0.028)]
    assert [b["a/top.0"][1] for b in tops] == sorted((b["a/top.0"][1] for b in tops), reverse=True) and len({b["a/top.0"][1] for b in tops}) == 4
    assert len({tuple(b["a/bottom"]) for b in tops}) == 1
    lines = {"type": "specs", "lines": [{"text": "8GB RAM", "at": 0.0}, {"text": "512GB SSD", "at": 0.0}]}
    near, far = (draw(pack, {**lines, "gap": g})[1] for g in (None, 0.028))
    assert far["a/line1"][1] - far["a/line0"][3] > near["a/line1"][1] - near["a/line0"][3] + 0.015
    assert js("t.layersKey([d.a], {}) === t.layersKey([d.b], {})", a=two, b={**two, "gap": 0.014}) is False


def test_titles_that_share_the_screen_move_as_one():
    items = [{"id": "a", "start": 0, "end": 1, "y": 700, "half": 50}, {"id": "b", "start": 3, "end": 5, "y": 600, "half": 40}, {"id": "c", "start": 4, "end": 5, "y": 700, "half": 40}]
    assert js("t.togetherAt(d.items, 800, 1000)", items=items) == {"a": 100, "b": 150, "c": 150}
    assert js("t.togetherAt(d.items, 950, 1000)", items=items) == {"a": 250, "b": 260, "c": 260}  # as far as the picture goes
