"""Specs that Sarvam spells out in Tamil letters become digits; everything else stays as it was spoken."""

import pytest

from services import llm
from services.spoken_specs import write_specs


def said(text):
    return [{"text": t, "start": float(i), "end": i + 0.9} for i, t in enumerate(text.split())]


@pytest.mark.parametrize("spoken, written", [
    ("எம் ஒன் மேக்ஸ் தேர்ட்டி டூ ஜிபி ரேம், ஒன் டிபி வேரியன்ட், டென் கோர் சிபியு, தேர்ட்டி டூ கோர் ஜிபியுங்க.",
     "M1 மேக்ஸ் 32 GB RAM, 1 TB வேரியன்ட், 10 core CPU, 32 core GPUங்க."),
    ("எம் ஒன் ப்ரோ, சிக்ஸ்டீன் ஜிபி ரேம், ஒன் டிபி ஸ்டோ...", "M1 ப்ரோ, 16 GB RAM, 1 TB ஸ்டோ..."),
    ("டென் கோ சிபியூ தேர்ட்டி டூ கோர் ஜிபியூங்க", "10 core CPU 32 core GPUங்க"),
    ("டூ ஃபிஃப்டி சிக்ஸ் ஜிபி", "256 GB"), ("ஃபைவ் ட்வெல்வ் ஜிபி", "512 GB"), ("ஒன் ட்வென்ட்டி எய்ட் ஜிபி", "128 GB"),
    ("டூ ஹண்ட்ரட் ஃபிஃப்டி சிக்ஸ் ஜிபி", "256 GB"), ("எய்ட் ஜிபி ரேம்", "8 GB RAM"), ("ஃபோர்ட்டீன் இன்ச்", "14 inch"),
])
def test_specs_in_digits(spoken, written):
    assert " ".join(w["text"] for w in write_specs(said(spoken))) == written


@pytest.mark.parametrize("text", [
    "ப்ரைஸ் எய்ட்டி எய்ட் எய்ட்டி எய்ட் ஓகே", "ஃபர்ஸ்ட் டே மாதிரி இல்ல செகண்ட் டே தேர்ட் டே", "ஒன் டே டூ டே", "ஜிபி ரேம் எவ்வளவு", "கோ நல்லா இருக்கு", "எம் சீரிஸ்", ""])
def test_other_words_stay(text):
    assert write_specs(said(text)) == said(text)


def test_a_number_said_twice_is_not_one_big_number():
    out = write_specs(said("தேர்ட்டி டூ தேர்ட்டி டூ ஜிபி"))
    assert [w["text"] for w in out] == ["தேர்ட்டி", "டூ", "32", "GB"]
    assert (out[2]["start"], out[2]["end"]) == (2.0, 3.9)  # the sound of both words


def test_the_quick_model_is_never_the_first_way_out():
    assert "gemini-3.6-flash" in llm.STRONG[:2]  # the newest models are often overloaded


def test_strong_models_start_together_and_the_stopgap_waits():
    import time
    from services.asr import SpeechError
    started, t0 = {}, time.monotonic()

    def ask(model):
        started[model] = time.monotonic() - t0
        if model == "newest":
            raise SpeechError("HTTP 503")
        if model == "stuck":
            time.sleep(1.5)
        time.sleep({"steady": 0.35}.get(model, 0))
        return {"from": model}
    assert llm._first_answer(ask, ("newest", "steady", "third", "lite"), [], 0.1, 2)[1] in ("steady", "third")
    assert started["steady"] < 0.08 and "lite" not in started
    started.clear()
    t0 = time.monotonic()
    assert llm._first_answer(ask, ("newest", "steady", "stuck", "lite"), [], 0.3, 2)[1] == "steady"  # not the quick, weak one
    t0 = time.monotonic()
    assert llm._first_answer(ask, ("newest", "stuck", "lite"), [], 0.1, 2)[1] == "lite" and time.monotonic() - t0 < 1.2
    assert llm._first_answer(ask, ("newest", "newest", "lite"), [], 5.0, 2)[1] == "lite"  # all failed: no waiting at all
