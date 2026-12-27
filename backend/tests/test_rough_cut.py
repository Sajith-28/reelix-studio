"""Rough-cut engine: silence, mistakes, keep-list, frame-accurate rendering, caption carry-over, provider contracts."""

import json
import os
import subprocess
import wave
import xml.etree.ElementTree as ET
from fractions import Fraction

import numpy as np
import pytest

from services import asr, captions, cutter, llm, pipeline, roughcut as rc, tanglish
from services.audio import get_video_info

RATE, FPS = 16000, 30


def speech(spans, duration, noise=0.0005, level=0.3):
    rng = np.random.default_rng(1)
    x = rng.normal(0, noise, int(duration * RATE))
    for s, e in spans:
        a, b = int(s * RATE), int(e * RATE)
        x[a:b] += level * np.sin(2 * np.pi * 180 * np.arange(b - a) / RATE)
    return x.astype(np.float32)


def W(*items):
    return [{"text": t, "start": s, "end": e} for t, s, e in items]


def said(text, step=0.3):
    return W(*[(t, i * step, i * step + step * 0.9) for i, t in enumerate(text.split())])


def cuts_for(spans, duration, words=None, **cfg):
    db = rc.loudness(speech(spans, duration), RATE)
    return rc.silence_cuts(db, words or [], FPS, duration, rc.settings_with_defaults(cfg))


# ───────────── silence ─────────────

@pytest.mark.parametrize("frames,is_cut", [(3, False), (4, False), (6, True), (12, True)])
def test_five_frame_rule(frames, is_cut):
    gap = frames / FPS
    cuts = cuts_for([(0, 1), (1 + gap, 2 + gap)], 2 + gap)
    assert bool(cuts) == is_cut
    if cuts:
        assert abs(cuts[0]["start"] - (1 + 1 / FPS)) < 0.03 and abs(cuts[0]["end"] - (1 + gap - 1 / FPS)) < 0.03


def test_silence_works_with_room_noise_and_quiet_speaker():
    x = speech([(0.5, 1.5), (2.0, 3.0)], 3.5, noise=0.004, level=0.08)
    found = rc.find_silences(rc.loudness(x, RATE), [], FPS, 3.5, rc.settings_with_defaults())
    assert len(found) == 3 and abs(found[1][0] - 1.5) < 0.04 and abs(found[1][1] - 2.0) < 0.04


def test_music_bed_falls_back_to_word_gaps():
    x = speech([(0, 4)], 4)  # constant level: silence is not audible
    found = rc.find_silences(rc.loudness(x, RATE), W(("a", 0, 1), ("b", 2, 4)), FPS, 4.0, rc.settings_with_defaults())
    assert found == [(1, 2)]


def test_tamil_doubled_stop_inside_a_word_is_not_silence():
    spans = [(0, 0.3), (0.5, 0.8)]  # 200 ms closure, 6 frames
    assert cuts_for(spans, 0.8)
    assert not cuts_for(spans, 0.8, W(("பக்கத்துல", 0, 0.8)))


# ───────────── mistakes ─────────────

def auto(text):
    ws = said(text)
    ms = rc.find_mistakes(ws)
    gone = {i for m in ms if m["confidence"] >= rc.AUTO_CONFIDENCE for i in range(m["i"], m["j"] + 1)}
    return " ".join(w["text"] for i, w in enumerate(ws) if i not in gone)


@pytest.mark.parametrize("raw,clean", [
    ("umm vanakkam nanba", "vanakkam nanba"),
    ("நான் நான் வீடியோ எடிட்டர்", "நான் வீடியோ எடிட்டர்"),
    ("ரொ ரொம்ப முக்கியம்", "ரொம்ப முக்கியம்"),
    ("இந்த வீடி- வீடியோ பாருங்க", "இந்த வீடியோ பாருங்க"),
    ("innaiku namma paaka innaiku namma paaka porom", "innaiku namma paaka porom"),
    ("இன்னைக்கு நம்ம பாக்க அ இன்னைக்கு நம்ம பாக்க போறோம்", "இன்னைக்கு நம்ம பாக்க போறோம்"),
    ("சின்ன சின்ன விஷயம்", "சின்ன சின்ன விஷயம்"),
    ("it is very very good in india", "it is very very good in india"),
    ("I am so sorry a apple", "I am so sorry a apple"),
    ("the the best best way", "the best way"),
])
def test_mistake_rules(raw, clean):
    assert auto(raw) == clean


def test_parallel_phrasing_is_only_a_suggestion():
    assert auto("neenga video panna views varum neenga video panna money varum").count("neenga") == 2


def test_ai_disagreement_demotes_rules_and_blocks_giant_cuts():
    rules = [{"type": "stammer", "i": 3, "j": 3, "confidence": 0.85, "reason": ""}]
    huge = [{"type": "retake", "i": 0, "j": 40, "confidence": 1.0, "reason": ""}]
    out = rc.merge_mistakes(rules, huge, True, 50)
    assert len(out) == 1 and out[0]["confidence"] < rc.AUTO_CONFIDENCE


# ───────────── keep-list ─────────────

def test_overrides_and_time_map():
    ws = W(("a", 0, 1), ("b", 1, 2), ("c", 2, 3))
    cut = [{"id": "x", "start": 1.0, "end": 2.0, "enabled": True}]
    assert rc.keep_segments(cut, ws, FPS, 90) == [(0, 30), (60, 90)]
    assert rc.keep_segments(cut, ws, FPS, 90, {"1": "keep"}) == [(0, 90)]
    assert (30, 60) not in rc.keep_segments([], ws, FPS, 90, {"1": "cut"})
    m = rc.TimeMap([(0, 30), (60, 90)], FPS)
    assert m.duration == 2 and m.to_edit(2.5) == 1.5 and m.to_edit(1.5) == 1 and m.to_source(1.5) == 2.5
    assert m.kept(1, 2) == 0 and m.kept(2, 3) == pytest.approx(1) and m.joints() == [1.0]


def test_everything_cut_still_leaves_a_video():
    cut = [{"id": "x", "start": 0, "end": 3, "enabled": True}]
    assert rc.keep_segments(cut, [], FPS, 90) == [(0, 90)]


# ───────────── captions ─────────────

@pytest.fixture(autouse=True)
def no_ai_for_captions(monkeypatch):
    monkeypatch.setattr(captions, "_ask_groq", lambda *a, **k: None)
    monkeypatch.setattr(captions, "ask_json", lambda *a, **k: (None, "off"))


def test_a_short_sentence_stays_whole_and_pauses_split():
    ws = said("one two three four") + W(("five", 3, 3.3))
    cards, _ = captions.build(ws, rc.TimeMap([(0, 150)], FPS), "English", "en")
    assert [c["translated_text"] for c in cards] == ["one two three four", "five"]


def test_tanglish_never_leaks_tamil_script():
    ws = said("இன்னைக்கு வீடியோ எடிட்டிங் பத்தி பாக்கலாம்")
    ws[1]["say"], ws[2]["say"] = "video", "editing"
    cards, _ = captions.build(ws, rc.TimeMap([(0, 90)], FPS), "Tanglish", "ta")
    text = " ".join(c["translated_text"] for c in cards)
    assert "video editing" in text and not tanglish.has_tamil(text)


def test_carry_over_keeps_edits_and_drops_cut_words():
    ws = said("one two three. four five six")
    old = rc.TimeMap([(0, 60)], FPS)
    cards = captions.finish(captions.build(ws, old, "English", "en")[0], old.duration)
    cards[0]["translated_text"] = "ONE 2 three"
    cards[1]["behind"] = True
    new = rc.TimeMap([(0, 9), (18, 60)], FPS)  # "two" removed
    moved = captions.finish(captions.carry_over(cards, old, new), new.duration)
    assert [c["translated_text"] for c in moved] == ["ONE three", "four five six"] and moved[1]["behind"]
    assert moved[1]["words"][0]["start"] == pytest.approx(0.6, abs=0.02)


# ───────────── rendering ─────────────

def numbered_video(path, frames, fps="30", extra=()):
    """Every frame shows its own number as 10 black/white bars; audio beeps on frames 60-63, 150-153."""
    w, h = 160, 90
    raw = bytearray()
    for n in range(frames):
        row = np.repeat([(255 if n >> b & 1 else 0) for b in range(10)], 16).astype(np.uint8)
        raw += np.tile(row, (h, 1)).tobytes()
    t = np.arange(int(frames / float(Fraction(fps)) * 48000)) / 48000
    f = t * float(Fraction(fps))
    tone = np.where(((f >= 60) & (f < 63)) | ((f >= 150) & (f < 153)), 0.8 * np.sin(2 * np.pi * 1000 * t), 0)
    wav = str(path) + ".wav"
    with wave.open(wav, "wb") as fh:
        fh.setnchannels(1); fh.setsampwidth(2); fh.setframerate(48000)
        fh.writeframes((tone * 32767).astype(np.int16).tobytes())
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}", "-r", fps, "-i", "-",
                    "-i", wav, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", *extra, str(path)], input=bytes(raw), check=True)


def read_numbers(path):
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "scale=160:90", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                       capture_output=True, check=True)
    fr = np.frombuffer(p.stdout, np.uint8).reshape(-1, 90, 160)
    return [sum(int(f[45, b * 16 + 8] > 127) << b for b in range(10)) for f in fr]


@pytest.mark.parametrize("fps", ["30", "30000/1001", "24000/1001"])
def test_cut_is_frame_exact_and_in_sync(tmp_path, fps):
    src, out = tmp_path / "in.mp4", str(tmp_path / "out.mp4")
    numbered_video(src, 200, fps)
    segs = [(5, 20), (50, 80), (81, 90), (140, 190)]
    cutter.render_cut(str(src), segs, Fraction(fps), out)
    want = [n for a, b in segs for n in range(a, b)]
    assert read_numbers(out) == want
    pcm = cutter._pcm(out)[:, 0].astype(float)
    loud = np.flatnonzero(np.abs(pcm) > 8000)
    first = loud[0] / 48000 * float(Fraction(fps))
    second = loud[loud > loud[0] + 48000 * 0.5][0] / 48000 * float(Fraction(fps))
    assert abs(first - want.index(60)) < 0.5 and abs(second - want.index(150)) < 0.5  # within half a frame


def test_hundreds_of_cuts(tmp_path):
    src, out = tmp_path / "in.mp4", str(tmp_path / "out.mp4")
    numbered_video(src, 1000)
    segs = [(n, n + 1) for n in range(0, 1000, 2)]
    cutter.render_cut(str(src), segs, Fraction(30), out)
    assert read_numbers(out) == list(range(0, 1000, 2))


def test_sideways_phone_video_reports_upright_size(tmp_path):
    flat, turned = tmp_path / "a.mp4", tmp_path / "b.mp4"
    numbered_video(flat, 10)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-display_rotation", "90", "-i", str(flat), "-c", "copy", str(turned)], check=True)
    info = get_video_info(str(turned))
    assert (info["width"], info["height"]) == (90, 160)


def test_premiere_xml_is_consistent():
    root = ET.fromstring(cutter.premiere_xml("My <Edit> & co", [{"path": "C:/clips/my video.mp4", "name": "my video.mp4", "first": 0, "frames": 200}], [(10, 40), (60, 100)],
                                             Fraction(30000, 1001), 1080, 1920).split("<!DOCTYPE xmeml>")[1])
    clips = root.findall(".//video/track/clipitem")
    assert [[int(c.find(k).text) for k in ("start", "end", "in", "out")] for c in clips] == [[0, 30, 10, 40], [30, 70, 60, 100]]
    assert len(root.findall(".//audio/track")) == 2 and root.find(".//ntsc").text == "TRUE"
    assert root.find(".//pathurl").text.endswith("my%20video.mp4")
    ids = {c.get("id") for c in root.iter("clipitem")}
    assert {e.text for e in root.iter("linkclipref")} == ids


# ───────────── providers (requests and replies follow the published API docs) ─────────────

class Reply:
    def __init__(self, body, status=200):
        self._b, self.status_code, self.headers, self.text = body, status, {}, json.dumps(body)

    def json(self):
        return self._b


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setenv("REELIX_IGNORE_DOTENV", "1")
    for k in ("SARVAM_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    for i in range(2, 10):
        monkeypatch.delenv(f"GEMINI_API_KEY_{i}", raising=False)
    asr._key_rest.clear()
    asr._key_turn.clear()
    monkeypatch.setattr(asr.time, "sleep", lambda s: None)
    return lambda *names: [monkeypatch.setenv(n, "test") for n in names]


@pytest.fixture
def wav(tmp_path):
    path = str(tmp_path / "a.wav")
    with open(path, "wb") as f:
        f.write(asr.wav_bytes(speech([(i, i + 0.7) for i in range(65)], 65), RATE))
    return path


def test_gemini_keys_take_turns_and_a_used_up_key_is_skipped(keys, monkeypatch):
    keys()
    for name, value in (("GEMINI_API_KEY", "a"), ("GEMINI_API_KEY_2", "b"), ("GEMINI_API_KEY_3", "c")):
        monkeypatch.setenv(name, value)
    used, bad = [], {}

    def post(url, **kw):
        k = kw["headers"]["x-goog-api-key"]
        used.append(k)
        return Reply({"error": {"message": "Quota exceeded, limit 20 per day"}}, 429) if k in bad else Reply({"ok": k})
    monkeypatch.setattr(asr.httpx, "post", post)
    assert [asr.gemini_post("/x", "m")["ok"] for _ in range(4)] == ["a", "b", "c", "a"]
    bad["b"] = 1
    used.clear()
    assert [asr.gemini_post("/x", "m")["ok"] for _ in range(4)] == ["c", "c", "a", "c"] and used.count("b") == 1
    assert asr.gemini_post("/x", "other")["ok"] == "a"  # limits are counted per model
    bad.update(a=1, c=1)
    with pytest.raises(asr.SpeechError):
        asr.gemini_post("/x", "m")
    assert not asr.gemini_ready("m") and asr.gemini_ready("another")


def test_an_overloaded_model_does_not_burn_every_key(keys, monkeypatch):
    keys()
    monkeypatch.setenv("GEMINI_API_KEY", "a,b")
    used = []
    monkeypatch.setattr(asr.httpx, "post", lambda url, **kw: used.append(1) or Reply({"error": {"message": "overloaded"}}, 503))
    with pytest.raises(asr.SpeechError):
        asr.gemini_post("/x", "m")
    assert len(used) == 1 and asr.gemini_ready("m")


def test_sarvam_chunks_long_audio_and_offsets_times(keys, wav, monkeypatch):
    keys("SARVAM_API_KEY")
    seen = []

    def post(url, **kw):
        size = (len(kw["files"]["file"][1]) - 44) / 2 / RATE
        seen.append((size, kw["data"]))
        return Reply({"language_code": "ta-IN", "words": [{"text": "வணக்கம்", "start": 0.1, "end": 0.5},
                                                             {"text": "நண்பா", "start": None, "end": None}]})
    monkeypatch.setattr(asr.httpx, "post", post)
    out = asr.transcribe(wav, "Tamil")
    assert len(seen) == 3 and max(s for s, _ in seen) < 30 and sum(s for s, _ in seen) == pytest.approx(65, abs=0.1)
    assert seen[0][1]["mode"] == "verbatim" and seen[0][1]["language_code"] == "ta-IN"
    starts = [w["start"] for w in out["words"]]
    assert out["engine"] == "sarvam" and out["language"] == "ta" and len(starts) == 6 and starts == sorted(starts)


def test_falls_back_to_gemini_when_sarvam_credits_run_out(keys, wav, monkeypatch):
    keys("SARVAM_API_KEY", "GEMINI_API_KEY")

    def post(url, **kw):
        if "sarvam" in url:
            return Reply({"error": {"message": "Quota exceeded"}}, 402)
        assert url.endswith("/v1beta/interactions") and kw["json"]["model"] == "gemini-transcribe-1"
        return Reply({"steps": [{"content": [{"type": "text", "annotations": [
            {"type": "word_info", "text": "வணக்கம்", "language_code": "ta", "start_offset": "0.100s", "end_offset": "0.400s"}]}]}]})
    monkeypatch.setattr(asr.httpx, "post", post)
    out = asr.transcribe(wav, "Tamil")
    assert out["engine"] == "gemini" and out["words"][0]["end"] == 0.4 and "credits" in out["notes"][0]


def test_no_keys_is_a_clear_message(keys, wav):
    with pytest.raises(asr.SpeechError, match="SARVAM_API_KEY"):
        asr.transcribe(wav, "Tamil")


def test_ai_pass_applies_valid_items_and_ignores_nonsense(keys, wav, monkeypatch):
    keys("GEMINI_API_KEY")
    answer = {"cuts": [{"from": 0, "to": 0, "type": "stammer", "confidence": 0.9, "reason": "broken"},
                       {"from": 9, "to": 99, "type": "retake"}, {"from": "x"}],
              "say": {"0": "ro", "1": "romba", "2": "video", "7": "ghost"}, "keywords": [2, 500]}
    monkeypatch.setattr(asr.httpx, "post", lambda url, **kw: Reply(
        {"candidates": [{"content": {"parts": [{"text": "hmm", "thought": True}, {"text": json.dumps(answer)}]}}]}))
    ws = said("ரொ ரொம்ப வீடியோ super")
    ms, engine, warning = pipeline.ai_pass(ws, wav, "Tanglish", lambda *a: None)
    assert engine == "gemini" and warning is None and [(m["i"], m["j"]) for m in ms] == [(0, 0)]
    assert ws[1]["say"] == "romba" and ws[2]["key"] and "say" not in ws[3]


def test_ai_outage_never_loses_the_edit(keys, monkeypatch):
    keys("GEMINI_API_KEY", "GROQ_API_KEY")
    monkeypatch.setattr(asr.httpx, "post", lambda url, **kw: Reply({"error": {"message": "overloaded"}}, 503))
    assert llm.ask_json("hi")[0] is None


def test_whole_pipeline_then_recut(keys, tmp_path, monkeypatch):
    """Upload → cut → strike a word → restore it, with only the network faked."""
    for name in ("UPLOADS", "PROJECTS", "TEMP"):
        d = tmp_path / name
        d.mkdir()
        monkeypatch.setattr(pipeline, name, str(d))
    keys("SARVAM_API_KEY")
    spans = [("umm", .5, .8), ("ரொ", 1.5, 1.7), ("ரொம்ப", 1.8, 2.3), ("முக்கியம்", 2.4, 3.0), ("நண்பா", 4.0, 4.6)]
    x = speech([(s, e) for _, s, e in spans], 6)
    a = tmp_path / "a.wav"
    a.write_bytes(asr.wav_bytes(x, RATE))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=180x320:r=30:d=6", "-i", str(a), "-pix_fmt",
                    "yuv420p", "-c:a", "aac", str(tmp_path / "UPLOADS" / "v.mp4")], check=True)
    monkeypatch.setattr(asr.httpx, "post", lambda url, **kw: Reply(
        {"language_code": "ta-IN", "words": [{"text": t, "start": s, "end": e} for t, s, e in spans]}))
    quiet = lambda *a: None  # noqa: E731
    v = pipeline.process(quiet, "ab12cd34", "v.mp4", "v.mp4", "Tamil", "Tanglish", {}, [])
    json.dumps(v)  # must survive the web layer: no NumPy values
    text = " ".join(c["translated_text"] for c in v["captions"])
    assert text == "romba mukkiyam nanba" and v["ai_engine"] is None and v["warnings"]
    assert v["duration"] < 2.3 and {c["type"] for c in v["cuts"] if c["enabled"]} >= {"filler", "stammer", "silence"}
    out = os.path.join(pipeline.UPLOADS, os.path.basename(v["video_url"]))
    assert get_video_info(out)["duration"] == pytest.approx(v["duration"], abs=0.05)

    v["captions"][0]["translated_text"] = "ROMBA mukkiyam"
    struck = pipeline.recut(quiet, "ab12cd34", v["captions"], {"overrides": {"4": "cut"}})
    assert [c["translated_text"] for c in struck["captions"]] == ["ROMBA mukkiyam"]
    back = pipeline.recut(quiet, "ab12cd34", struck["captions"], {})
    assert [c["translated_text"] for c in back["captions"]] == ["ROMBA mukkiyam", "nanba"]
    loose = pipeline.recut(quiet, "ab12cd34", back["captions"], {"settings": {"silence": False}})
    assert loose["duration"] > back["duration"] + 1


# ───────────── what the free engines get wrong (seen with real Tamil audio) ─────────────

def test_words_are_trimmed_to_their_sound_and_hidden_sounds_surface():
    # The engine reported two back-to-back words; the audio has: word, umm, ro, word.
    db = rc.loudness(speech([(0.5, 1.0), (1.6, 2.0), (2.5, 2.6), (3.0, 3.5)], 4), RATE)
    out = rc.fit_words_to_sound(W(("இது", 0.5, 3.0), ("ரொம்ப", 3.0, 4.0)), db)
    assert [bool(w.get("sound")) for w in out] == [False, True, True, False]
    assert out[0]["end"] == pytest.approx(1.0, abs=0.04) and out[3]["end"] == pytest.approx(3.5, abs=0.04)
    kinds = rc.find_mistakes(out)
    assert [(m["i"], m["confidence"] >= rc.AUTO_CONFIDENCE) for m in kinds] == [(1, True), (2, True)]


def test_word_ending_in_a_pause_keeps_its_caption():
    db = rc.loudness(speech([(0.5, 0.8), (1.5, 2.0)], 2.2), RATE)
    ws = rc.fit_words_to_sound(W(("easy", 0.5, 1.5), ("next", 1.5, 2.2)), db)
    cuts = rc.finalize_cuts(rc.silence_cuts(db, ws, FPS, 2.2, rc.settings_with_defaults()))
    cards, _ = captions.build(ws, rc.TimeMap(rc.keep_segments(cuts, ws, FPS, 66), FPS), "Tanglish", "ta")
    assert " ".join(c["translated_text"] for c in cards) == "easy next"


def test_long_untranscribed_speech_is_never_cut_silently():
    db = rc.loudness(speech([(0, 3), (3.5, 4)], 4.2), RATE)
    m = rc.find_mistakes(rc.fit_words_to_sound(W(("hello", 3.5, 4)), db))
    assert len(m) == 1 and m[0]["confidence"] < rc.AUTO_CONFIDENCE


def test_swallowed_retake_is_restored_and_cut(keys, wav, monkeypatch):
    keys("GEMINI_API_KEY")
    ws = W(("vanakkam", 0, .5), ("innaikku", 1, 1.9), ("namma", 2.4, 3), ("paakka", 3, 3.5), ("porom", 3.5, 4), ("umm", 5, 5.3))
    answer = {"fix": {"1": ["innaikku", "namma", "paakka"], "C2": ["innaikku", "namma", "paakka", "porom"], "9": ["x"]},
              "cuts": [{"from": 5, "to": 5, "type": "filler", "confidence": 0.9}]}
    monkeypatch.setattr(asr.httpx, "post", lambda url, **kw: Reply({"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}]}))
    ms, _, _ = pipeline.ai_pass(ws, wav, "Tanglish", lambda *a: None)
    merged = rc.merge_mistakes(rc.find_mistakes(ws), ms, True, len(ws))
    gone = {i for m in merged if m["confidence"] >= rc.AUTO_CONFIDENCE for i in range(m["i"], m["j"] + 1)}
    assert " ".join(w["text"] for i, w in enumerate(ws) if i not in gone) == "vanakkam innaikku namma paakka porom"
    assert [w["start"] for w in ws] == sorted(w["start"] for w in ws)


def test_stalled_model_is_overtaken():
    import threading
    release = threading.Event()

    def ask(model):
        return {"from": model} if model == "good" else release.wait(5) and {}
    assert llm._first_answer(ask, ("stuck", "good"), [], patience=0.05) == ({"from": "good"}, "good")
    release.set()


# ───────────── bloopers: whole takes that went wrong (patterns from a real client shoot) ─────────────

def take(*lines):
    """'text' lines spoken at 0.3 s a word; a number is a pause in seconds."""
    out, t = [], 0.0
    for x in lines:
        if isinstance(x, (int, float)):
            t += x
            continue
        for w in x.split():
            out.append({"text": w, "start": round(t, 2), "end": round(t + 0.28, 2)})
            t += 0.3
    return out


def clean(ws):
    ms = rc.merge_mistakes(rc.find_mistakes(ws) + rc.find_bloopers(ws), [], False, len(ws))
    gone = {i for m in ms if m["confidence"] >= rc.AUTO_CONFIDENCE for i in range(m["i"], m["j"] + 1)}
    return " ".join(w["text"] for i, w in enumerate(ws) if i not in gone)


@pytest.mark.parametrize("ws,want", [
    # gives up, says sorry, checks the phone for 20 s, starts the sentence again a little differently
    (take("indha plants daily valarum.", 0.3, "so sometimes indha chedi leaves-la problem irundhuchu-nna saari.", 20,
          "um indha leaves yellow-aa irundhuchu-nna neenga water kammi pannunga."),
     "indha plants daily valarum. indha leaves yellow-aa irundhuchu-nna neenga water kammi pannunga."),
    # two failed attempts, the second long and nearly complete, and no "sorry" after it
    (take("idhe maadhiri unga rose chedi rose chedi weak saari.", 1.3,
          "idhe maadhiri unga rose chedi weak-aa irundhuchu-nna morning evening rendu velai thanni ootthumbodhu growth nallaa vara aaguradhukku", 4,
          "so idhe maadhiri unga rose chedi weak-aa irundhuchu-nna morning evening thanni rendu velai ootthumbodhu growth nallaa varum."),
     "so idhe maadhiri unga rose chedi weak-aa irundhuchu-nna morning evening thanni rendu velai ootthumbodhu growth nallaa varum."),
    # the recogniser "finished" the abandoned attempt with full stops
    (take("idhe maadhiri unga rose chedi weak-aa irundhuchu-nna morning evening thanni ootthumbodhu poochi vara. aaguradhukku.", 4,
          "so idhe maadhiri unga rose chedi weak-aa irundhuchu-nna morning evening thanni ootthunga."),
     "so idhe maadhiri unga rose chedi weak-aa irundhuchu-nna morning evening thanni ootthunga."),
    # Tamil script, cue words between takes
    (take("இதனால வலி குறையும்.", 1.5, "சோ", 0.4, "um", 3, "சோ தினமும் நடங்க.", 1.7, "அடுத்தது", 1.4, "இத பத்தி கமெண்ட் பண்ணுங்க."),
     "இதனால வலி குறையும். சோ தினமும் நடங்க. இத பத்தி கமெண்ட் பண்ணுங்க."),
    # wrong pronoun corrected at once
    (take("weak-aa irundhuchu-nna unga neenga daily walk pannunga"), "weak-aa irundhuchu-nna neenga daily walk pannunga"),
    # "retake" called out, nothing similar follows
    (take("vanakkam makkale.", 1, "retake", 1, "indha video-la oru tips paakalaam."), "vanakkam makkale. indha video-la oru tips paakalaam."),
    # three attempts: only the last stays
    (take("innaikku namma oru pudhu", 1.2, "innaikku namma oru pudhu recipe", 1.2, "innaikku namma oru pudhu recipe paakka porom."),
     "innaikku namma oru pudhu recipe paakka porom."),
])
def test_bloopers_are_cut_without_ai(ws, want):
    assert clean(ws) == want


@pytest.mark.parametrize("ws", [
    take("morning walk pannunga weight kuraiyum.", 0.7, "evening walk pannunga stress kuraiyum."),       # parallel points
    take("morning rendu glass water kudinga adhu romba nalladhu.", 1.8, "night rendu glass milk kudinga adhu romba nalladhu."),
    take("unga knee joint-ku indha exercise pannunga.", 0.9, "unga hip joint-ku indha exercise pannunga."),
    take("first point water kudinga.", 0.6, "second point nallaa thoongunga."),
    take("unga kitta sorry solla vendiya avasiyam illa nu avar sonnaaru."),                                  # "sorry" as content
    take("unga knee joint-a suthi muscles irukku", 0.4, "adhu romba important."),
    take("ok bro thank you thank you"),
])
def test_good_speech_is_left_alone(ws):
    assert clean(ws) == " ".join(w["text"] for w in ws)


def test_noise_without_words_is_cut_however_loud():
    db = rc.loudness(speech([(0, 1), (1.3, 5.6), (6, 7)], 7), RATE)  # rustling and phone handling from 1.3 to 5.6
    found = rc.find_silences(db, W(("a", 0, 1), ("b", 6, 7)), FPS, 7.0, rc.settings_with_defaults())
    assert found == [(1, 6)]


def test_hidden_half_word_is_placed_on_its_sound():
    # "video un-" was reported as "video" 0.5-1.2; silence follows, then the full word
    db = rc.loudness(speech([(0, 1.2), (1.5, 2.2)], 2.4), RATE)
    out = rc.restore_chunk(W(("indha", 0, 0.5), ("video", 0.5, 1.2), ("ungalukku", 1.5, 2.2)), ["indha", "video", "un-", "ungalukku"], db)
    assert [w["text"] for w in out] == ["indha", "video", "un-", "ungalukku"]
    assert out[0]["end"] == 0.5 and 0.7 < out[2]["start"] < 1.1 and out[2]["end"] == pytest.approx(1.2) and out[3]["start"] == 1.5
    assert any(m["i"] == 2 and m["confidence"] >= rc.AUTO_CONFIDENCE for m in rc.find_mistakes(out))


def test_hesitation_glued_to_a_word_is_split_off():
    x = speech([(0, 0.3), (0.38, 0.9), (1.2, 1.7)], 2)
    db = rc.loudness(x, RATE)
    out = rc.fit_words_to_sound(W(("உங்க", 0, 0.9), ("joints", 1.2, 1.7)), db)
    assert [bool(w.get("sound")) for w in out] == [False, True, False] and 0.28 < out[1]["start"] < 0.42
    long_word = rc.fit_words_to_sound(W(("ஸ்ட்ரென்தனிங்", 0, 0.9), ("joints", 1.2, 1.7)), db)
    assert not any(w.get("sound") for w in long_word)


def ai_cut(i, j, conf=0.95):
    return {"type": "blooper", "i": i, "j": j, "confidence": conf, "reason": "retake"}


@pytest.mark.parametrize("trusted", [True, False])
def test_ai_can_never_cut_the_last_good_take(trusted):
    ws = take("idhe maadhiri unga rose chedi weak saari.", 1.5, "idhe maadhiri unga rose chedi weak-aa irundhuchu-nna morning evening", 3,
              "so idhe maadhiri unga rose chedi weak-aa irundhuchu-nna morning evening thanni ootthunga.", 1, "comment pannunga makkale.")
    last = next(i for i, w in enumerate(ws) if w["text"] == "so")
    ai = [ai_cut(0, 6), ai_cut(7, last - 1), ai_cut(last, last + 9)]  # the AI wants all three attempts gone
    out = rc.merge_mistakes(rc.find_mistakes(ws) + rc.find_bloopers(ws), ai, trusted, len(ws), ws)
    gone = {i for m in out if m["confidence"] >= rc.AUTO_CONFIDENCE for i in range(m["i"], m["j"] + 1)}
    assert gone == set(range(last))


def test_only_the_strong_ai_may_cut_unrepeated_talk():
    ws = take("vanakkam makkale.", 1, "camera konjam left-la thiruppu bro light seriya illa.", 1, "innaikku oru recipe paakalaam.")
    ai = [ai_cut(2, 8)]
    strong, weak = (rc.merge_mistakes([], ai, t, len(ws), ws)[0]["confidence"] for t in (True, False))
    assert strong >= rc.AUTO_CONFIDENCE > weak


# ───────────── the second listen: half words the recogniser tidies away ─────────────

HALF = W(("அப்ப", 0, .3), ("வீடியோ", .3, .9), ("உங்களுக்கு", 1.1, 1.6), ("தான்.", 1.6, 1.9), ("எல்லா", 2.5, 3))


def test_half_word_before_the_real_word_is_found_and_cut():
    spans = rc.speech_chunks(HALF, gap=0.12)
    heard = [W(("அப்ப", 0, .3), ("வீடியோ", .3, .6), ("உனக்கு.", .6, .9)), W(("உங்களுக்கு", 1.1, 1.6), ("தான்", 1.6, 1.9)), W(("எல்லா", 2.5, 3))]
    found = rc.hidden_half_words(HALF, spans, heard)
    assert [(i, w["text"], w["start"], w["end"]) for i, w in found] == [(1, "உனக்கு.", .6, .9)]
    ws = [dict(w) for w in HALF]
    ai = pipeline._apply_fixes(ws, [ai_cut(4, 4)], [], None, found)
    assert ws[ai[0]["i"]]["text"] == "எல்லா"  # the AI's own cut still points at its word
    out = rc.merge_mistakes(rc.find_mistakes(ws), [], True, len(ws), ws)
    assert [(ws[m["i"]]["text"], m["confidence"] >= rc.AUTO_CONFIDENCE) for m in out] == [("உனக்கு.", True)]
    assert ws[1]["end"] == .6  # "video" keeps its own sound


@pytest.mark.parametrize("alone", [
    [("அப்ப", 0, .3), ("வீடியோ", .3, .9)],                               # nothing new
    [("அப்ப", 0, .3), ("வீடியோவ", .3, .9)],                              # only another spelling
    [("அப்ப", 0, .3), ("வீடியோ", .3, .6), ("நன்றி", .6, .9)],            # does not lead into the next word
    [("something", 0, .3), ("else", .3, .6), ("உனக்கு", .6, .9)],          # the two listens do not line up
])
def test_second_listen_raises_no_false_alarm(alone):
    spans = rc.speech_chunks(HALF, gap=0.12)
    assert rc.hidden_half_words(HALF, spans, [W(*alone), [], []]) == []


def test_shuffled_pieces_map_back_to_the_original_time(keys, monkeypatch):
    keys("GEMINI_API_KEY")
    x = speech([(0, 1), (1.5, 2), (3, 4.5)], 5)
    spans = [(0, 1), (1.5, 2), (3, 4.5)]

    def fake(path, code, terms):  # order on the shuffled tape: span 0, span 2, span 1
        tape, rate = asr.read_wav(path)
        runs = [(a * rc.HOP, b * rc.HOP) for a, b in rc._runs(rc.loudness(tape, rate) > -30) if b - a > 5]
        # like the real engine: the last word of a stretch is reported as lasting right up to the next one
        ends = [a for a, _ in runs[1:]] + [len(tape) / rate]
        return [{"text": n, "start": a, "end": e} for n, (a, _), e in zip(("first", "third", "second"), runs, ends)], "ta"
    monkeypatch.setattr(asr, "_gemini", fake)
    heard = asr.listen_in_pieces(x, RATE, spans)
    assert [h[0]["text"] for h in heard] == ["first", "second", "third"]
    assert all(abs(h[0]["start"] - s) < 0.05 and abs(h[0]["end"] - e) < 0.1 for h, (s, e) in zip(heard, spans))


# ───────────── good words the AI tried to remove (from real runs) ─────────────

@pytest.mark.parametrize("text,cut,kept", [
    ("adhu joint pain-aa kaattum for example", (1, 2), "adhu joint pain-aa kaattum for example"),
    ("proper exercise a- proper guidance-oda pannunga", (1, 2), "proper exercise proper guidance-oda pannunga"),
    ("aduthadhu remember joint health mukkiyam", (0, 1), "remember joint health mukkiyam"),
    ("embryo develop aagura oru oru stage-um mukkiyam", (3, 5), "embryo develop aagura oru oru stage-um mukkiyam"),
    ("so idhe maadhiri pannunga", (0, 0), "so idhe maadhiri pannunga"),
    ("indha vee- video paarunga", (1, 1), "indha video paarunga"),
])
def test_ai_cannot_remove_words_that_are_needed(text, cut, kept):
    ws = said(text)
    out = rc.merge_mistakes([], [ai_cut(*cut)], True, len(ws), ws)
    gone = {i for m in out if m["confidence"] >= rc.AUTO_CONFIDENCE for i in range(m["i"], m["j"] + 1)}
    assert " ".join(w["text"] for i, w in enumerate(ws) if i not in gone) == kept


def test_next_sentence_may_start_with_the_same_words():
    assert auto("idhu IVF incubator-nu solluvaanga. IVF incubator vandhu oru equipment") == \
        "idhu IVF incubator-nu solluvaanga. IVF incubator vandhu oru equipment"


def test_hdr_phone_footage_becomes_normal_video(tmp_path):
    src, out = tmp_path / "hdr.mov", str(tmp_path / "sdr.mp4")
    # HLG grey card: signal 0.5 is about 22% light and must land clearly above mid-dark, neutral, not washed out
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x808080:s=320x180:r=30:d=1", "-vf", "format=yuv420p10le", "-c:v", "libx265",
                    "-x265-params", "log-level=error:colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc", str(src)], check=True)
    info = get_video_info(str(src))
    assert info["transfer"] == "arib-std-b67"
    cutter.render_cut(str(src), [(0, 20)], Fraction(30), out, has_audio=False, transfer=info["transfer"])
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", out, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    rgb = np.frombuffer(p.stdout, np.uint8).reshape(-1, 3).mean(axis=0)
    assert rgb.max() - rgb.min() < 4 and 85 < rgb.mean() < 135
    assert get_video_info(out)["transfer"] == "bt709"


def test_skipped_speech_is_heard_again(keys, monkeypatch):
    keys("GROQ_API_KEY")
    x = speech([(0, 1), (2, 3.6), (3.8, 5.2), (6, 7)], 7.2)
    ws = rc.fit_words_to_sound(W(("one", 0, 1), ("four", 6, 7)), rc.loudness(x, RATE))
    assert sum(1 for w in ws if w.get("sound")) == 2
    asked = []

    def post(url, **kw):
        asked.append((len(kw["files"]["file"][1])))
        return Reply({"language": "tamil", "words": [{"word": "two", "start": 0.2, "end": 1.6}, {"word": "three", "start": 2.0, "end": 3.2}]})
    monkeypatch.setattr(asr.httpx, "post", post)
    got = asr.fill_gaps(x, RATE, ws)
    assert [w["text"] for w in got] == ["one", "two", "three", "four"] and len(asked) == 1 and got[1]["start"] == pytest.approx(2.05, abs=0.02)
    assert asr.fill_gaps(x, RATE, got) is None


def test_backup_engine_spells_the_shop_words(keys, wav, monkeypatch):
    keys("GROQ_API_KEY")
    said_ = ["M1", " MACS,", "THAT2", "GBRAM,", "THAT", "2", "core"]
    monkeypatch.setattr(asr.httpx, "post", lambda url, **kw: Reply({"language": "tamil", "words": [{"word": t, "start": i, "end": i + 0.9} for i, t in enumerate(said_)]}))
    assert [w["text"] for w in asr.transcribe(wav, "Tamil")["words"]] == ["M1", "Max", "32", "GBRAM,", "32", "core"]


def test_restart_keeps_the_first_word_of_the_good_take():
    assert clean(take("Hi friends, namma store-la paatheenganna last few...", 0.9, "Hi", 0.35, "friends, namma store-la paatheenganna last few days neraya per")) == \
        "Hi friends, namma store-la paatheenganna last few days neraya per"


def test_half_word_is_found_even_when_word_times_hide_the_pause():
    # Whisper style: "ungalukku" is reported from 0.8, though the voice stops at 0.9 and resumes at 1.1
    ws = W(("indha", 0, .3), ("video", .3, .8), ("உங்களுக்கு", .8, 1.6), ("தான்", 1.6, 1.9))
    spans, heard = [(0, .9), (1.1, 1.9)], [W(("indha", 0, .3), ("video", .3, .62), ("உனக்கு,", .62, 1.0)), W(("உங்களுக்கு", 1.1, 1.6), ("தான்", 1.6, 1.9))]
    found = rc.half_words_by_sound(ws, spans, heard)
    assert [(i, w["text"], w["start"], w["end"]) for i, w in found] == [(1, "உனக்கு,", .62, .9)]
    pipeline._apply_fixes(ws, [], [], None, found)
    assert [(w["text"], w["start"], w["end"]) for w in ws][1:4] == [("video", .3, .62), ("உனக்கு,", .62, .9), ("உங்களுக்கு", 1.1, 1.6)]
    same = [W(("indha", 0, .3), ("video", .3, .9)), heard[1]]
    assert rc.half_words_by_sound(ws, spans, same) == []
