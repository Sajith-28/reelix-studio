"""The arithmetic of the timeline on the page, and its text lines compared with the exporter's."""

import json
import os
import subprocess

from services import lanes

NODE = ["node", os.path.join(os.path.dirname(__file__), "timeline_node.mjs")]


def test_the_page_moves_trims_and_cuts_as_it_should():
    done = subprocess.run(NODE, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0 and "ok" in done.stdout, done.stderr[-1500:]


def test_text_lines_stand_at_the_same_height_on_the_page_and_in_the_export():
    cases = [[s, n] for s in ({"yPercent": 76, "fontSize": 30}, {"yPercent": 20, "fontSize": 64, "lineHeight": 0.9}, {"position": "top"}, {"position": "center", "fontSize": 14}, {}) for n in range(5)]
    got = json.loads(subprocess.run([*NODE, "lift"], input=json.dumps(cases), capture_output=True, text=True, encoding="utf-8", timeout=60, check=True).stdout)
    want = [lanes.lifted(s, n).get("yPercent") for s, n in cases]
    assert all((a is None and b is None) or abs(a - b) < 0.011 for a, b in zip(got, want)), list(zip(got, want))
