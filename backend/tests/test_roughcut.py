"""Rough cut, captions and hand-off files, tested on synthetic speech with known answers."""

import wave
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from services import captions as cap
from services import roughcut, stt
from services.export import join_audio, premiere_xml
from services.llm import LLMUnavailable
from services.tamil import has_tamil, romanize
from services.timeline import edited_captions, keep_ranges, map_time, visible_captions

FPS, RATE = 30.0, 16000


def speech(plan, noise=0.0008, seed=1):
    """plan: [(word or None, seconds)] → (samples, words). None is silence."""
    rng = np.random.default_rng(seed)
    out, words, t = [], [], 0.0
    for word, seconds in plan:
        n = int(seconds * RATE)
        x = rng.normal(0, noise, n)
        if word:
            env = np.minimum(1, np.minimum(np.arange(n), np.arange(n)[::-1]) / (0.012 * RATE))
            x += 0.2 * env * np.sin(2 * np.pi * 180 * np.arange(n) / RATE)
            if word != "?":
                words.append({"word": word, "start": round(t, 3), "end": round(t + seconds, 3)})
        out.append(x)
        t += seconds
    return np.concatenate(out).astype(np.float32), words


def cuts_for(plan, **options):
    samples, words = speech(plan)
    db = roughcut.loudness(samples, RATE)
    return roughcut.build_cuts(db, words, len(samples) / RATE, FPS, roughcut.find_mistakes(words), options), words


def words_of(text, step=0.4, gap=0.15):
    return [{"word": w, "start": round(i * step, 3), "end": round((i + 1) * step - gap, 3)} for i, w in enumerate(text.split())]


def mistakes(text, **kw):
    ws = words_of(text, **kw)
    return [(" ".join(w["word"] for w in ws[m["first"]:m["last"] + 1]), m["kind"], m["sure"]) for m in roughcut.find_mistakes(ws)]


# ── Silence ──

def test_five_silent_frames_are_cut_and_four_are_not():
    five, _ = cuts_for([("naan", .5), (None, 5.6 / FPS), ("poren", .5), (None, 3.6 / FPS), ("inga", .5)])
    silences = [c for c in five if c["kind"] == "silence"]
    assert len(silences) == 1
    assert 0.5 <= silences[0]["start"] and silences[0]["end"] <= 0.5 + 5.6 / FPS + 0.01


def test_min_silence_setting_and_noisy_room():
    plan = [("naan", .5), (None, .3), ("poren", .5), (None, .8), ("inga", .5)]
    assert len([c for c in cuts_for(plan, min_silence_frames=15)[0] if c["kind"] == "silence"]) == 1
    samples, words = speech(plan, noise=0.012)
    cuts = roughcut.build_cuts(roughcut.loudness(samples, RATE), words, 2.6, FPS, [], {})
    assert [c["kind"] for c in cuts] == ["silence", "silence"]


def test_doubled_consonant_inside_a_word_survives():
    samples, _ = speech([("a", .3), (None, .2), ("b", .3), (None, .5), ("c", .3)])
    words = [{"word": "paattu", "start": 0, "end": .8}, {"word": "nalla", "start": 1.3, "end": 1.6}]
    cuts = roughcut.build_cuts(roughcut.loudness(samples, RATE), words, 1.6, FPS, [], {})
    assert len(cuts) == 1 and cuts[0]["start"] > .7


def test_music_bed_uses_word_gaps():
    samples, words = speech([("naan", .5), (None, .6), ("poren", .5)], noise=0.08)
    cuts = roughcut.build_cuts(roughcut.loudness(samples, RATE), words, 1.6, FPS, [], {})
    assert len(cuts) == 1 and .55 < cuts[0]["start"] and cuts[0]["end"] < 1.05


def test_constant_sound_and_total_silence_do_not_crash():
    for samples in (np.zeros(RATE, np.float32), np.full(RATE, .3, np.float32)):
        roughcut.build_cuts(roughcut.loudness(samples, RATE), [], 1.0, FPS, [], {})


def test_waveform_bars_cover_equal_time():
    db = np.full(2290, -80.0)
    db[1145:] = -20.0
    bars = roughcut.waveform(db)
    assert len(bars) == 600 and [i for i, v in enumerate(bars) if v > 50][0] == 300


# ── Stammers and retakes ──

def test_broken_word_is_cut_and_the_next_full_word_kept():
    assert mistakes("intha வீ- வீடியோ paarunga") == [("வீ-", "stutter", True)]
    assert mistakes("intha vid video paarunga") == [("vid", "stutter", True)]


def test_last_take_of_a_repeated_phrase_is_kept():
    assert mistakes("naan innaiku solla naan innaiku solla poren") == [("naan innaiku solla", "retake", True)]


def test_fillers_and_repeats():
    assert mistakes("naan um inga poren") == [("um", "filler", True)]
    assert mistakes("naan naan poren") == [("naan", "stutter", True)]


@pytest.mark.parametrize("text", ["சின்ன சின்ன vishayam", "romba romba nalla", "naan naanum poren", "video videos ellam"])
def test_natural_tamil_repetition_is_not_auto_cut(text):
    assert not any(sure for _, _, sure in mistakes(text))


def test_unlabelled_sound_is_suggested_not_cut():
    cuts, _ = cuts_for([("naan", .5), (None, .4), ("?", .3), (None, .4), ("poren", .5)])
    noise = [c for c in cuts if c["kind"] == "noise"]
    assert len(noise) == 1 and noise[0]["enabled"] is False


def test_llm_retake_needs_supporting_evidence():
    ws = words_of("naan innaiku video edit panna innaiku video edit pannalaam super content irukku")
    sure = roughcut.llm_mistakes(ws, lambda s, u: {"remove": [{"from": 0, "to": 4, "type": "false_start"}]})
    unsure = roughcut.llm_mistakes(ws, lambda s, u: {"remove": [{"from": 9, "to": 9, "type": "retake"}, {"from": "x"}, {"from": 5, "to": 99}]})
    assert [m["sure"] for m in sure] == [True]
    assert [m["sure"] for m in unsure] == [False]


# ── Timeline maths ──

CUTS = [{"start": 1.0, "end": 2.0, "kind": "silence", "enabled": True}, {"start": 3.0, "end": 3.5, "kind": "stutter", "enabled": True},
        {"start": 4.0, "end": 5.0, "kind": "silence", "enabled": False}]


def test_keep_ranges_and_mapping():
    keeps = keep_ranges(CUTS, 6.0, FPS)
    assert keeps == [(0, 30), (60, 90), (105, 180)]
    assert [round(map_time(t, keeps, FPS), 3) for t in (0.5, 1.5, 2.0, 3.2, 6.0)] == [0.5, 1.0, 1.0, 2.0, 4.5]


def test_cut_words_leave_captions_but_silence_never_removes_words():
    card = {"id": 1, "start": 2.5, "end": 4.6, "translated_text": "naan vi- video", "keywords": [],
            "words": [{"word": "naan", "start": 2.5, "end": 2.9}, {"word": "vi-", "start": 3.05, "end": 3.4}, {"word": "video", "start": 3.6, "end": 4.6}]}
    out = edited_captions([card], CUTS, 6.0, FPS)
    assert out[0]["translated_text"] == "naan video"
    assert out[0]["words"][1]["start"] == pytest.approx(2.1)
    all_silent = [{"start": 0, "end": 6, "kind": "silence", "enabled": True}]
    assert visible_captions([card], all_silent) == [card]


def test_joined_audio_length_matches_video_frames():
    samples = np.ones((48000 * 6, 2), np.float32)
    keeps = keep_ranges(CUTS, 6.0, FPS)
    joined = join_audio(samples, keeps, FPS)
    assert len(joined) == round(sum(b - a for a, b in keeps) / FPS * 48000)
    assert joined[48000 - 1, 0] == 0  # faded to zero at the first join


def test_premiere_xml_is_contiguous():
    info = {"fps": 30000 / 1001, "width": 1080, "height": 1920, "duration": 6.0, "has_audio": True}
    root = ET.fromstring(premiere_xml("A & B", "my reel.mp4", [(0, 30), (60, 90)], info).split("<!DOCTYPE xmeml>")[1])
    clips = root.findall(".//video/track/clipitem")
    assert [[int(c.find(k).text) for k in ("start", "end", "in", "out")] for c in clips] == [[0, 30, 0, 30], [30, 60, 60, 90]]
    assert root.find(".//sequence/rate/ntsc").text == "TRUE"
    assert root.find(".//pathurl").text.endswith("my%20reel.mp4")


# ── Speech API parsing ──

def test_gemini_and_whisper_responses():
    g = stt.parse_gemini({"candidates": [{"content": {"parts": [{"audioTranscription": {"languageCode": "ta", "words": [
        {"word": "நான்", "endOffset": "0.400s"}, {"word": "video", "startOffset": "0.450s", "endOffset": "0.900s"}]}}]}}]})
    assert g["words"][0] == {"word": "நான்", "start": 0.0, "end": 0.4} and g["language"] == "ta"
    w = stt.parse_whisper({"language": "tamil", "words": [{"word": " a", "start": 0, "end": .3}, {"word": "ghost", "start": 5, "end": 5.5}],
                           "segments": [{"start": 4.9, "end": 6, "no_speech_prob": .9, "avg_logprob": -1.5}]})
    assert [x["word"] for x in w["words"]] == ["a"]
    assert len(stt.WHISPER_TAMIL_PROMPT) <= 800


# ── Captions ──

def test_tanglish_is_one_to_one_and_keeps_true_word_times(monkeypatch):
    ws = words_of("நான் வீடியோல சொல்றேன் நண்பர்களே")
    monkeypatch.setattr(cap, "complete_json", lambda s, u: {"words": {"0": "naan", "1": "video la", "2": "சொல்றேன்"}, "emphasis": [1, 77]})
    cards, notices = cap.build_captions(ws, [], "Tanglish")
    text = " ".join(c["translated_text"] for c in cards)
    assert text.startswith("naan video la solren") and not has_tamil(text) and not notices
    words = [w for c in cards for w in c["words"]]
    assert words[0]["start"] == ws[0]["start"] and words[1]["start"] == ws[1]["start"] and words[2]["end"] == ws[1]["end"]
    assert "video" in [k for c in cards for k in c["keywords"]]


def test_tanglish_works_offline(monkeypatch):
    def down(*_):
        raise LLMUnavailable("quota")
    monkeypatch.setattr(cap, "complete_json", down)
    cards, notices = cap.build_captions(words_of("வணக்கம் நான் இருக்கு"), [], "Tanglish")
    assert cards[0]["translated_text"] == "vanakkam naan irukku" and notices


def test_cut_words_do_not_shrink_cards(monkeypatch):
    monkeypatch.setattr(cap, "complete_json", lambda s, u: {})
    ws = words_of("naan vi- video edit panren inga")
    cuts = [{"start": .4, "end": .75, "kind": "stutter", "enabled": True}]
    cards, _ = cap.build_captions(ws, cuts, "Tanglish")
    assert visible_captions(cards, cuts)[0]["translated_text"] == "naan video edit panren"
    assert "vi-" in cards[0]["translated_text"]


def test_english_is_translated_by_sentence_inside_spoken_time(monkeypatch):
    ws = words_of("நான் வீடியோ எடிட் பண்றேன்.")
    monkeypatch.setattr(cap, "complete_json", lambda s, u: {"lines": {"0": {"text": "I am editing the video.", "emphasis": ["editing"]}}})
    cards, _ = cap.build_captions(ws, [], "English")
    assert " ".join(c["translated_text"] for c in cards) == "I am editing the video."
    assert all(c["estimated"] for c in cards) and cards[-1]["end"] <= ws[-1]["end"] + .01


@pytest.mark.parametrize("tamil,latin", [("வணக்கம்", "vanakkam"), ("பாருங்க,", "paarunga,"), ("வெற்றி", "vetri"), ("video-ல", "video-la")])
def test_fallback_spelling(tamil, latin):
    assert romanize(tamil) == latin
