"""Every word of a client title is a piece of its own: it looks as before, and words, lines and titles can be moved apart or together."""

import json
import os
import shutil
import subprocess

import numpy as np
import pytest

LIB = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "src", "lib", "clientStage.js")).replace("\\", "/")


def js(body):
    if not shutil.which("node"):
        pytest.skip("needs Node")
    code = f"import * as s from 'file:///{LIB.lstrip('/')}';\nconst out = (() => {{ {body} }})();\nconsole.log(JSON.stringify(out));"
    done = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr[-800:]
    return json.loads(done.stdout)


PAIR = "const e = { id: 'a', type: 'pair', top: 'Namma Store Ku', bottom: 'Nishanth Bro', parts: { bottom: { font: 'client:Heavy', dx: 0.1 } } };"


def test_new_titles_come_apart_and_keep_their_look():
    got = js(PAIR + "return s.eachWord(e);")
    assert got["split"] == ["top", "bottom"]
    assert got["parts"]["bottom.0"] == got["parts"]["bottom.1"] == {"font": "client:Heavy", "dx": 0.1}


def test_what_would_change_its_look_stays_whole():
    assert js("const p = [{ type: 'pair', top: '25k - 35k', bottom: 'Budget', rise: true }, { type: 'media', query: 'a b' }, { type: 'pair', top: 'A B', parts: { top: { size: 1.4 } } }]; return s.eachWordOf(p) === p;")


def test_words_keep_their_look_while_the_line_is_retyped():
    got = js(PAIR + """let x = s.eachWord(e); x = { ...x, parts: { ...x.parts, 'top.0': { font: 'Poppins:900', size: 2 } } };
        const more = { ...x, ...s.retype(x, 'top', 'Hello big world') }; const one = { ...more, ...s.retype(more, 'top', 'Hello') };
        const less = { ...x, ...s.retype(x, 'bottom.0', '') };
        return { more: [more.top, more.parts['top.0']], one: [one.top, one.split, one.parts.top], less: [less.bottom, less.split, less.parts.bottom] };""")
    assert got["more"] == ["Hello big world", {"font": "Poppins:900", "size": 2}]
    assert got["one"] == ["Hello", ["bottom"], {"font": "Poppins:900", "size": 2}]
    assert got["less"] == ["Bro", ["top"], {"font": "client:Heavy", "dx": 0.1}]


LAYER = """const L = { W: 540, H: 960 }; const layer = { anchor: [0.5, 0.75], parts: [
    { key: 'top.0', box: [0.2, 0.68, 0.4, 0.72], size: 1, grow: 1 }, { key: 'top.1', box: [0.45, 0.68, 0.6, 0.72], size: 1, grow: 1 }, { key: 'bottom', box: [0.3, 0.74, 0.7, 0.8], size: 1, grow: 1 }] };
    const e = { id: 'a', type: 'pair', top: 'Hello world', bottom: 'Friends', split: ['top'], parts: {} };
    const at = (x, k) => { const p = s.poseOf('a/' + k, x, layer, {}, L); return [p.x, p.y, p.scale, p.rot]; };"""


def test_a_word_moves_alone_and_a_line_moves_together():
    got = js(LAYER + """const w = s.poseOf('a/top.1', e, layer, {}, L); const one = { ...e, ...s.valuesFor('a/top.1', e, layer, { ...w, x: w.x + 50, y: w.y - 30 }, L) };
        const l = s.poseOf('a/top', e, layer, {}, L); const all = { ...e, ...s.valuesFor('a/top', e, layer, { ...l, x: l.x + 20, y: l.y + 10, scale: 2 * l.scale, rot: 90 }, L) };
        return { before: [at(e, 'top.0'), at(e, 'top.1'), at(e, 'bottom')], one: [at(one, 'top.0'), at(one, 'top.1'), at(one, 'bottom')], all: [at(all, 'top.0'), at(all, 'top.1'), at(all, 'bottom')], line: [l.x, l.y] };""")
    a, b, c = (np.array(got[k]) for k in ("before", "one", "all"))
    assert np.allclose(b[1][:2] - a[1][:2], [50, -30], atol=0.1) and np.allclose(b[[0, 2]], a[[0, 2]], atol=0.1)
    middle = np.array(got["line"])
    for i in (0, 1):  # turned by 90° and twice as large around the middle of the line, then moved
        dx, dy = (a[i][:2] - middle) * 2
        assert np.allclose(c[i][:2], middle + [20 - dy, 10 + dx], atol=0.2) and np.allclose(c[i][2:], [2, 90], atol=0.01)
    assert np.allclose(c[2], a[2], atol=0.1)


def test_words_drawn_apart_look_like_the_line(tmp_path):
    from services import clients, compositor
    d = tmp_path / "demo"
    d.mkdir()
    pack = {"id": "demo", "name": "Demo", "path": str(d), "handles": {"follow": "F", "followed": "F"}, "options": {}}
    assert clients.ROLES
    st = compositor.Studio(pack, {"spec_style": "gold"}, 270, 480, 30.0, 5.0)
    e = {"id": "a", "type": "pair", "top": "Namma Store Ku", "bottom": "Nishanth Bro", "start": 0.0, "end": 1.6}
    for t in (0.2, 0.8, 1.5):
        frames = []
        for x in (e, {**e, "split": ["top", "bottom"]}):
            f = np.full((480, 270, 3), 110, np.uint8)
            st.title(f, x, t)
            frames.append(f.astype(int))
        assert np.abs(frames[0] - frames[1]).max() <= 6
        assert t != 0.8 or np.abs(frames[0] - 110).max() > 60  # something was drawn at all


def _line(fill, shadow="soft", text="Bro", only=None):
    from services import clients, compositor
    return compositor.Line(os.path.join(clients.FONTS, "Anton-Regular.ttf"), text, 120, fill, 1.0, shadow=shadow, only=only)


def test_letters_have_light_and_depth():
    """The client's colour in the middle, lighter at the top and deeper at the foot; a dark edge and shade around the letters."""
    from services import compositor
    ln = _line(compositor.LEAF)
    solid = ln.alpha > 0.995
    row = lambda y: (ln.ink[y] / np.maximum(ln.alpha[y], 1e-3)[:, None])[solid[y] & (ln.ink[y][:, 1] > 150)].mean(0)  # noqa: E731
    high, middle, low = (row(int(ln.top + (ln.bottom - ln.top) * k)) for k in (0.12, 0.5, 0.88))
    assert high[2] > middle[2] > low[2] and np.abs(middle - np.array(compositor.LIME)).max() < 24
    below = ln.alpha[ln.bottom + 4, ln.left:ln.right].mean()
    far = ln.alpha[min(ln.h - 1, ln.bottom + 45), ln.left:ln.right].mean()
    assert below > 0.35 and far < 0.12


def test_a_word_wears_the_colours_of_its_whole_line():
    from services import compositor
    text = "Gyu ace"  # the second word has neither a capital nor a tail
    whole, word = _line(compositor.LEAF, text=text), _line(compositor.LEAF, text=text, only=(4, 7))
    assert np.array_equal(whole.col, word.col)


def test_every_shadow_can_be_drawn():
    from services import compositor
    for shadow in ("soft", "block", "hard", "none"):
        ln = _line(compositor.SUN, shadow)
        assert ln.ink.shape[:2] == ln.alpha.shape and np.isfinite(ln.ink).all() and 0 <= ln.alpha.min() and ln.alpha.max() <= 1.0001
        assert (ln.ink <= 255.5 * np.maximum(ln.alpha, 1e-3)[..., None] + 1).all()  # premultiplied: never brighter than white


def test_splitting_a_line_in_another_font_moves_nothing(tmp_path):
    from services import clients, compositor
    d = tmp_path / "demo"
    d.mkdir()
    pack = {"id": "demo", "name": "Demo", "path": str(d), "handles": {"follow": "F", "followed": "F"}, "options": {}}
    st = compositor.Studio(pack, {"spec_style": "gold"}, 540, 960, 30.0, 5.0)
    look = {"font": "Anton:400"}
    assert clients.font_file(pack, look["font"])
    one = {"id": "a", "type": "model", "text": "M1 Pro", "start": 0.0, "end": 2.4, "parts": {"text": look}}
    two = {**one, "split": ["text"], "parts": {"text": look, "text.0": look, "text.1": look}}
    frames = []
    for e in (one, two):
        f = np.full((960, 540, 3), 110, np.uint8)
        st.title(f, e, 1.5)
        frames.append(f.astype(int))
    assert np.abs(frames[0] - frames[1]).max() <= 12
