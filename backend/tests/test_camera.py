"""The camera of a client edit: automatic zooms that cut nobody out, the editor's own framing, and the same picture on the page and in the export."""

import json
import os
import shutil
import subprocess

import pytest

from services import camera, studio

LIB = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "src", "lib", "camera.js")).replace("\\", "/")
TITLES = [{"id": "a", "type": "pair", "start": 0.2, "end": 1.2}, {"id": "b", "type": "specs", "start": 6.0, "end": 8.0}, {"id": "c", "type": "media", "layout": "card", "start": 13.0, "end": 15.0},
          {"id": "d", "type": "follow", "start": 18.0, "end": 20.0}]
TWO = [[float(t), 0.12, 0.93, 0.3] for t in range(21)]  # two people, one at the right edge
ONE = [[float(t), 0.55, 0.8, 0.2] for t in range(21)]   # one person, right of the middle


def made(who, full=False):
    els = TITLES if not full else [*TITLES[:2], {"id": "f", "type": "media", "layout": "full", "file": "x", "start": 9.0, "end": 11.0}, {**TITLES[2]}]
    front = [e for e in els if e["type"] in studio.FRONT or e["type"] == "follow"]
    return camera.plan(els, 21.0, front, who, lambda t: t + 3)


def seen(view, x):
    """Where a point of the picture lands in the frame."""
    z, left, _ = view
    return left + z * x


@pytest.mark.parametrize("who", [TWO, ONE])
@pytest.mark.parametrize("amount", [1, 2])
def test_nobody_is_cut_out(who, amount):
    keys, moments = made(who)
    for n in range(0, 2100, 7):
        v = camera.view(keys, moments, {"zoom_amount": amount}, n / 100)
        assert -0.001 <= seen(v, who[0][1]) and seen(v, who[0][2]) <= 1.001 and v[2] + v[0] * who[0][3] >= -0.001


def test_one_person_still_gets_a_real_zoom_and_without_the_rule_it_is_the_old_one():
    keys, moments = made(ONE)
    assert max(camera.view(keys, moments, {}, n / 10)[0] for n in range(210)) > 1.4
    old = camera.view(*made(()), {}, 4.0)
    assert old[0] == pytest.approx(camera.TALK) and old[1] == pytest.approx((1 - camera.TALK) * 0.5)
    assert camera.view(*made(TWO), {"keep_people": False}, 4.0) == pytest.approx(old)


def test_the_picture_always_fills_the_frame():
    for options in ({}, {"frame": {"z": 1.6, "x": 0.1, "y": 0.9}}, {"zooms": [{"at": 6.15, "z": 2.4, "x": 0, "y": 1}], "frame": {"z": 1.2, "x": 1, "y": 0}}, {"zoom": False}):
        for full in (False, True):
            keys, moments = made(ONE, full)
            for n in range(0, 2100, 11):
                z, x, y = camera.view(keys, moments, options, n / 100)
                assert z >= 0.9999 and x <= 1e-6 and y <= 1e-6 and x + z >= 1 - 1e-6 and y + z >= 1 - 1e-6


def test_every_zoom_can_be_changed_alone():
    keys, moments = made(TWO)
    talk = next(m for m in moments if m and m["kind"] == "talk")
    t = (talk["start"] + talk["end"]) / 2
    own = {"zooms": [{"at": talk["at"], "z": 1.8, "x": 0.0, "y": 0.0}]}
    assert camera.view(keys, moments, own, t) == pytest.approx((1.8, 0.0, 0.0))
    assert camera.view(keys, moments, {"zooms": [{"at": talk["at"], "off": True}]}, t) == pytest.approx((1, 0, 0))
    assert camera.view(keys, moments, own, 14.0) == camera.view(keys, moments, {}, 14.0)  # the others stay
    assert camera.view(keys, moments, {"zoom": False}, t) == (1.0, 0.0, 0.0)
    assert camera.view(keys, moments, {"zoom": False, "frame": {"z": 2, "x": 1, "y": 0.5}}, t) == pytest.approx((2, -1, -0.5))


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_page_and_export_have_the_same_camera():
    cases = []
    for who in (TWO, ONE, ()):
        for full in (False, True):
            keys, moments = made(who, full)
            for o in ({}, {"zoom": False}, {"zoom_amount": 1.7}, {"keep_people": False, "zoom_amount": 0.5}, {"frame": {"z": 1.5, "x": 0.2, "y": 0.8}}, {"zooms": [{"at": 16.2, "z": 1.3, "x": 0.9}, {"at": 5.0, "off": True}], "frame": {"z": 1.1}}, {"frame": None, "zooms": None}):
                cases.append([keys, moments, o, [n / 4 for n in range(84)]])
    code = f"import * as c from 'file:///{LIB.lstrip('/')}'; import {{ readFileSync }} from 'fs';\nconsole.log(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).map(([k, m, o, ts]) => ts.map((t) => c.viewAt(k, m, o, t)))));"
    page = json.loads(subprocess.run(["node", "--input-type=module", "-e", code], input=json.dumps(cases), capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    for (keys, moments, o, ts), got in zip(cases, page):
        for t, v in zip(ts, got):
            assert v == pytest.approx(camera.view(keys, moments, o, t), abs=1e-6), (o, t)


@pytest.mark.skipif(not shutil.which("node"), reason="node is not installed")
def test_pulling_moves_the_picture_with_the_pointer():
    keys, moments = made(ONE)
    layers = {"zoom": keys, "moments": moments}
    code = (f"import * as c from 'file:///{LIB.lstrip('/')}'; const l = {json.dumps(layers)}; const v = (o, t) => c.viewAt(l.zoom, l.moments, o, t);\n"
            "const a = { frame: { z: 2, x: 0.5, y: 0.5 } }; const quiet = 9.0 - 2.4; const b = c.pulled(a, l, quiet, { dx: 0.1, dy: -0.05 });\n"
            "const t = (l.moments[1].start + l.moments[1].end) / 2; const m = c.pulled({}, l, t, { factor: 1.5 }); const n = c.pulled(m, l, t, { dx: -0.05 });\n"
            "console.log(JSON.stringify({ a: v(a, quiet), b: v(b, quiet), m: v(m, t), n: v(n, t), first: c.pulled({}, l, quiet, { dx: 0.05 }).frame, again: c.withZoom(n, l.moments[1], null).zooms }));")
    out = json.loads(subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert out["b"][1] - out["a"][1] == pytest.approx(0.1, abs=0.002) and out["b"][2] - out["a"][2] == pytest.approx(-0.05, abs=0.002)
    assert out["m"][0] > 1.5 and out["n"][1] - out["m"][1] == pytest.approx(-0.05, abs=0.002) and out["first"]["z"] == 1.2 and out["again"] == []
