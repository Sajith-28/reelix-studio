"""Words that go over to the caption before or after: in the order they are said, with their times, and with the style they had."""

import json
import os
import shutil
import subprocess

import pytest

LIB = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "src", "lib", "captionText.js")).replace("\\", "/")


def move(captions, at, chosen, direction, special="() => []"):
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    code = f"""import {{ readFileSync }} from 'node:fs'; import * as t from 'file:///{LIB.lstrip('/')}';
        const g = t.moveWords(JSON.parse(readFileSync(0, 'utf8')), {at}, {json.dumps(chosen)}, '{direction}', {special}); console.log(JSON.stringify(g));"""
    done = subprocess.run(["node", "--input-type=module", "-e", code], input=json.dumps(captions), capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr[-700:]
    return json.loads(done.stdout)


def card(n, start, text, keywords=(), **more):
    return {"id": n, "start": start, "end": start + len(text.split()), "translated_text": text, "keywords": list(keywords), "words": [{"word": w, "start": start + i, "end": start + i + 1, "wid": 10 * n + i} for i, w in enumerate(text.split())], **more}


TALK = [card(1, 0, "hi friends", ["friends"]), card(2, 2, "namma store-ku mohan vandhirukkaaru", ["store-ku"]), card(3, 6, "best price", ["price"])]


def look(got):
    return [(c["id"], c["translated_text"], c["start"], c["end"], c["keywords"]) for c in got["captions"]]


def test_two_words_go_to_the_caption_before():
    got = move(TALK, 1, [1, 0], "previous")
    assert look(got) == [(1, "hi friends namma store-ku", 0, 4, ["store-ku", "friends"]), (2, "mohan vandhirukkaaru", 4, 6, []), (3, "best price", 6, 8, ["price"])]
    assert got["at"] == 0 and got["picked"] == [2, 3] and [w["wid"] for w in got["captions"][0]["words"]] == [10, 11, 20, 21]


def test_two_words_go_to_the_next_caption():
    got = move(TALK, 1, [2, 3], "forward")
    assert look(got) == [(1, "hi friends", 0, 2, ["friends"]), (2, "namma store-ku", 2, 4, ["store-ku"]), (3, "mohan vandhirukkaaru best price", 4, 8, ["price"])]
    assert got["at"] == 2 and got["picked"] == [0, 1]


def test_words_between_and_beside_go_along_so_the_talk_keeps_its_order():
    assert look(move(TALK, 1, [2, 0], "previous"))[0][1] == "hi friends namma store-ku mohan"
    assert look(move(TALK, 1, [1], "forward"))[2][1] == "store-ku mohan vandhirukkaaru best price"


def test_a_caption_that_gave_all_its_words_is_gone():
    got = move(TALK, 1, [0, 1, 2, 3], "forward")
    assert look(got) == [(1, "hi friends", 0, 2, ["friends"]), (2, "namma store-ku mohan vandhirukkaaru best price", 2, 8, ["store-ku", "price"])] and got["at"] == 1
    assert move(TALK, 0, [0], "previous") is None and move(TALK, 2, [0], "forward") is None


def test_emphasised_words_stay_emphasised_on_both_sides():
    talk = [TALK[0], {**TALK[1], "chosen": True, "words": [{**w, **({"em": True} if i < 2 else {})} for i, w in enumerate(TALK[1]["words"])]}]
    # the caption before was not touched yet: the word its template made special stays special
    got = move(talk, 1, [0], "previous", "(c) => (c.chosen ? c.words.flatMap((w, i) => (w.em ? [i] : [])) : [1])")
    assert [[(w["word"], bool(w.get("em"))) for w in c["words"]] for c in got["captions"]] == [
        [("hi", False), ("friends", True), ("namma", True)], [("store-ku", True), ("mohan", False), ("vandhirukkaaru", False)]]
    assert [c["chosen"] for c in got["captions"]] == [True, True]


def test_a_caption_that_was_retyped_gets_times_for_its_words():
    talk = [TALK[0], {**TALK[1], "translated_text": "namma puthu store-ku mohan sir vandhirukkaaru"}]
    got = move(talk, 1, [0, 1], "previous")
    a, b = got["captions"]
    assert a["translated_text"] == "hi friends namma puthu" and len(a["words"]) == 4 and 2 < a["end"] == b["start"] == b["words"][0]["start"] < 6
