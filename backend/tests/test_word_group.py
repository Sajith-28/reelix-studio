"""Several words changed as one: together they move, grow and turn around their common middle, and keep their place to each other."""

import json
import os
import shutil
import subprocess

import numpy as np
import pytest

LIB = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "src", "lib", "wordGroup.js")).replace("\\", "/")


def js(body):
    if not shutil.which("node"):
        pytest.skip("needs Node")
    code = f"import * as g from 'file:///{LIB.lstrip('/')}';\nconsole.log(JSON.stringify((() => {{ {body} }})()));"
    done = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr[-600:]
    return json.loads(done.stdout)


WORDS = "const w = [{ i: 0, look: { dx: 0, dy: 0, size: 1, rot: 0 }, at: [100, 200] }, { i: 2, look: { dx: 0.1, dy: 0, size: 2, rot: 10, font: 'Anton' }, at: [200, 200] }]; const v = { W: 400, H: 800 };"


def test_words_move_together_by_the_same_way():
    a = js(WORDS + "return g.groupLooks(w, { dx: 40, dy: -80 }, v);")
    assert a["0"] == pytest.approx({"dx": 0.1, "dy": -0.1, "size": 1, "rot": 0})
    assert (a["2"]["dx"], a["2"]["dy"], a["2"]["size"], a["2"]["rot"], a["2"]["font"]) == (pytest.approx(0.2), pytest.approx(-0.1), 2, 10, "Anton")


def test_words_grow_and_turn_around_their_middle():
    big = js(WORDS + "return g.groupLooks(w, { about: [150, 200], scale: 2 }, v);")
    assert (big["0"]["dx"] * 400, big["2"]["dx"] * 400) == (pytest.approx(-50), pytest.approx(40 + 50)) and (big["0"]["size"], big["2"]["size"]) == (2, 4)
    turned = js(WORDS + "return g.groupLooks(w, { about: [150, 200], turn: 90 }, v);")
    assert np.allclose([turned["0"]["dx"] * 400, turned["0"]["dy"] * 800], [50, -50]) and np.allclose([turned["2"]["dx"] * 400 - 40, turned["2"]["dy"] * 800], [-50, 50])
    assert (turned["0"]["rot"], turned["2"]["rot"]) == (90, 100)
    # no word may leave the allowed sizes, and none may be left behind by the others
    far = js(WORDS + "return g.groupLooks(w, { about: [150, 200], scale: 9 }, v);")
    assert (far["0"]["size"], far["2"]["size"]) == (2.5, 5)


def test_what_a_click_chooses():
    got = js("""return [g.clicked(['a'], 'b', true), g.clicked(['a', 'b'], 'a', true), g.clicked(['a'], 'a', true), g.clicked(['a', 'b'], 'b', false), g.clicked(['a', 'b'], 'c', false), g.clicked([], 'a', true)];""")
    assert got == [{"now": ["a", "b"], "later": None}, {"now": ["a", "b"], "later": ["b"]}, {"now": ["a"], "later": None}, {"now": ["a", "b"], "later": ["b"]}, {"now": ["c"], "later": None}, {"now": ["a"], "later": None}]
