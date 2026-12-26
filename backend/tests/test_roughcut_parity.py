"""The browser preview (lib/roughCut.js) must cut the same frames and words as the export (services/timeline.py)."""

import json
import os
import random
import shutil
import subprocess

import pytest

from services.roto import roto_style
from services.timeline import keep_ranges, visible_captions

NODE = shutil.which("node")
LIB = os.path.join(os.path.dirname(__file__), "../../frontend/src/lib/roughCut.js")
SCRIPT = """
import { pathToFileURL } from 'node:url';
import { readFileSync } from 'node:fs';
const m = await import(pathToFileURL(process.argv[1]).href);
const cases = JSON.parse(readFileSync(0, 'utf8'));
console.log(JSON.stringify(cases.map((c) => ({
  keeps: m.keepRanges(c.cuts, c.duration, c.fps), captions: m.visibleCaptions(c.captions, c.cuts), style: m.rotoStyle(c.style) }))));
"""


@pytest.mark.skipif(NODE is None, reason="node is required to run the JS core")
def test_preview_and_export_agree():
    rng, cases = random.Random(7), []
    for _ in range(150):
        dur = rng.uniform(2, 20)
        cuts = [{"start": s, "end": s + rng.uniform(0, 1.5), "enabled": rng.random() > .3,
                 "kind": rng.choice(["silence", "stutter", "retake", "noise"])}
                for s in (round(rng.uniform(0, dur), 3) for _ in range(rng.randint(0, 14)))]
        caps, t = [], 0.0
        while t < dur - 1:
            words = [{"word": f"w{i}", "start": round(t + i * .25, 3), "end": round(t + i * .25 + .2, 3)} for i in range(rng.randint(1, 5))]
            text = " ".join(w["word"] for w in words) + (" extra" if rng.random() < .1 else "")
            caps.append({"id": len(caps), "start": words[0]["start"], "end": words[-1]["end"], "words": words,
                         "translated_text": text, "estimated": rng.random() < .2})
            t = words[-1]["end"] + .1
        cases.append({"cuts": cuts, "duration": dur, "fps": rng.choice([24, 25, 30, 30000 / 1001, 60]), "captions": caps,
                      "style": {"fontSize": rng.choice([28, 32, 34]), "rotoScale": rng.choice([1.5, 1.8])}})
    out = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT, os.path.abspath(LIB)], input=json.dumps(cases),
                         capture_output=True, text=True, check=True).stdout
    for case, js in zip(cases, json.loads(out)):
        assert [list(k) for k in keep_ranges(case["cuts"], case["duration"], case["fps"])] == js["keeps"]
        assert visible_captions(case["captions"], case["cuts"]) == js["captions"]
        assert roto_style(case["style"]) == js["style"]
