"""Every spelling stays with the word it belongs to, also when the AI left one out; found in a real video whose shop and customer had vanished."""

import json

import pytest

from services import pipeline, roughcut as rc, studio, tanglish

HEARD = "okay ஹாய் பிரண்ட்ஸ், நம்ம ஸ்டோருக்கு கௌதம் ப்ரோ வந்திருக்காரு. ஏ டூ ஒன் ஃபோர் ஒன் மாடல் பர்ச்சேஸ் பண்ணிருக்காங்க, இன்டெல் சீரிஸ். இதுக்குறதுல பெஸ்ட் பிரைஸ் குடுத்திருக்கோம். சோ, நம்மகிட்ட சர்வீஸ்".split()
SLIPPED = "hi prants, namma store-ku goutham bro vandhirukkaaru. ae doo one four one model purchase pannirukkaanga, intel series. ithukkurathula irukkuradhula price kuduthirukkoma. so, namma-kitta service".split()


def video(say=True):
    out = [{"text": t, "start": round(i * 0.4, 2), "end": round(i * 0.4 + 0.35, 2)} for i, t in enumerate(HEARD)]
    out[0]["sound"] = True
    for i, v in enumerate(SLIPPED if say else []):
        out[i]["say"] = v  # as it was saved: each spelling one word too early
    return out


def test_a_list_that_slipped_finds_its_place():
    out, where = tanglish.in_step({i: t for i, t in enumerate(HEARD) if i}, dict(enumerate(SLIPPED)))
    assert (out[3], out[4], out[5], out[6], out[7]) == ("namma", "store-ku", "goutham", "bro", "vandhirukkaaru.")
    assert out[15] == "pannirukkaanga," and out[24] == "service" and where[4] == 5
    assert all(tanglish.alike(HEARD[i], v) >= 0.3 for i, v in out.items())


def test_a_right_list_is_left_alone():
    say = {1: "hi", 2: "friends", 3: "namma", 4: "store-ku", 5: "gautham", 6: "bro", 7: "vandhirukkaaru", 9: "two", 14: "purchase", 19: "best", 20: "price"}
    assert tanglish.in_step({i: t for i, t in enumerate(HEARD) if i}, say)[0] == say


@pytest.mark.parametrize("word, spelling", [("ஸ்டோருக்கு", "store-ku"), ("பிரைஸ்", "price"), ("சர்வீஸ்", "service"), ("கௌதம்", "gautham"), ("ஃபோர்", "four"), ("எடிட்டிங்", "editing"), ("வீடியோ", "video")])
def test_a_spelling_sounds_like_its_word(word, spelling):
    assert tanglish.alike(word, spelling) >= 0.5


def test_the_ai_answer_is_put_in_step(monkeypatch):
    words = video(say=False)
    monkeypatch.setattr(pipeline.asr, "compressed", lambda p: None)
    monkeypatch.setattr(pipeline, "_second_listen", lambda *a: ([], None))
    # It is asked for 0…23 without gaps, and answers with "friends" left out
    say = {str(k): v for k, v in enumerate(["hi", *SLIPPED[2:]])}
    monkeypatch.setattr(pipeline, "ask_json", lambda prompt, *a, **k: ({"say": say, "keywords": [3]}, "gemini") if "Tanglish spelling" in prompt else ({"cuts": []}, "gemini"))
    pipeline.ai_pass(words, "x.wav", "Tanglish", lambda *a: None)
    assert [w.get("say") for w in words[3:8]] == ["namma", "store-ku", "goutham", "bro", "vandhirukkaaru."] and "say" not in words[0]
    assert [i for i, w in enumerate(words) if w.get("key")] == [5]  # the highlight moves along: the name
    got = studio.rule_elements(words)
    assert [(e["top"], e["bottom"]) for e in got[:3]] == [("Hi", "Friends"), ("Namma Store Ku", "Goutham Bro"), ("Vandhu Irukaru", "")]


def test_an_older_project_is_mended_when_it_is_opened():
    words = video()
    plan = [{"id": "e1", "type": "pair", "top": "Hi", "bottom": "Friends", "w0": 1, "w1": 2, "enabled": True, "dx": 0.1}, {"id": "e2", "type": "pair", "top": "Best", "bottom": "Price", "w0": 19, "w1": 20, "enabled": True}]
    p = {"words": words, "target": "Tanglish", "client": "ameen", "plan": json.loads(json.dumps(plan)), "options": {}, "segments": [(0, 400)], "fps": [30, 1],
         "captions": [{"id": 1, "start": 1.2, "end": 2.4, "translated_text": "store-ku goutham MY-EDIT", "keywords": ["goutham"], "words": [{"word": t, "start": 0, "end": 1, "wid": i} for i, t in ((3, "store-ku"), (4, "goutham"), (5, "MY-EDIT"))]}]}
    assert pipeline.put_in_step(p)
    assert p["captions"][0]["translated_text"] == "namma store-ku MY-EDIT"
    titles = [(e.get("top"), e.get("bottom")) for e in p["plan"]]
    assert ("Namma Store Ku", "Goutham Bro") in titles and titles[0] == ("Hi", "Friends") and p["plan"][0]["dx"] == 0.1 and ("Best", "Price") in titles
    assert len({e["id"] for e in p["plan"]}) == len(p["plan"])
    assert not pipeline.put_in_step(p)  # once is enough


@pytest.mark.parametrize("spoken, want", [
    ("hi friends gautham bro vandhirukkaaru avar", ("Gautham Bro", "Vandhu Irukaru")), ("hi friends innaikku priya madam vandhu irukkaanga", ("Priya Madam", "Vandhu Irukanga")),
    ("hi friends namma showroom-ku kaushik anna vandhaaru", ("Namma Showroom Ku", "Kaushik Anna")), ("hi friends namma kadai-ku ravi sir vandhirukkaaru", ("Namma Kadai Ku", "Ravi Sir")),
    ("hi friends indha laptop super-aa irukku bro", None)])
def test_a_customer_is_named_with_or_without_the_shop(spoken, want):
    ws = [{"text": t, "start": i * 0.4, "end": i * 0.4 + 0.35} for i, t in enumerate(spoken.split())]
    got = [(e.get("top"), e.get("bottom")) for e in studio.rule_elements(ws)][1:]
    assert (got[0] if got else None) == want
