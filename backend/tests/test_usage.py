"""How many more videos can be made today."""

import json

import pytest

from services import asr, llm, usage

KEYS = ["key-one", "key-two", "key-three"]


def left():
    return usage.left(llm.STRONG, KEYS)


def test_a_fresh_day_and_what_is_used():
    first = left()
    assert first["videos"] == first["best"] > 20 and first["made"] == 0 and first["bound"] == "ai" and first["cloud"] is None
    for _ in range(30):
        usage.answered("gemini-3.8-flash", KEYS[0])  # more than its limit: never below nothing
    assert 0 < first["best"] - left()["best"] <= 9
    for m in llm.STRONG:
        for k in KEYS:
            usage.full(m, k, 25)
    assert left()["videos"] == 0
    assert not any(k in open(usage.FILE, encoding="utf-8").read() for k in KEYS)


def test_what_a_video_needs_is_measured():
    before = left()["best"]
    for _ in range(12):
        was = usage.before()
        for _ in range(8):
            usage.asked("review")
        usage.video(was)
    after = left()
    assert after["made"] == 12 and after["best"] < before / 2  # long talks need more requests


def test_every_video_lowers_the_number():
    seen = [left()["videos"]]
    for _ in range(5):
        was = usage.before()
        usage.asked("review")
        usage.video(was)
        seen += [left()["videos"], left()["videos"]]
    assert all(a >= b for a, b in zip(seen, seen[1:])) and seen[0] - seen[-1] >= 5 and seen[1] == seen[2]


def test_a_new_day_starts_afresh_and_keeps_what_was_learnt(monkeypatch):
    usage.full("gemini-3.8-flash", KEYS[0], 7)
    usage.video(usage.before())
    data = json.load(open(usage.FILE))
    data["day"] = "2020-01-01"
    json.dump(data, open(usage.FILE, "w"))
    d = usage._load()
    assert d["made"] == 0 and d["full"] == {} and d["limits"] == {"gemini-3.8-flash": 7}
    name, at = usage._google_day(1798407000)  # 27 December 2026, 21:30 in Los Angeles minus a bit
    assert name == "2026-12-27" and at == 1798444800.0  # 28 December, 08:00 UTC = 1:30 in the afternoon in India


def test_google_names_the_limit(monkeypatch):
    class Res:
        status_code = 429
        headers = {}
        text = json.dumps({"error": {"message": "You exceeded your current quota", "details": [{"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier", "quotaValue": "20"}]}]}})

        def json(self):
            return json.loads(self.text)
    monkeypatch.setattr(asr, "gemini_keys", lambda: KEYS[:1])
    monkeypatch.setattr(asr.stop, "call", lambda *a, **k: Res())
    monkeypatch.setattr(asr, "_key_rest", {})
    with pytest.raises(asr.SpeechError):
        asr.gemini_post("/x", "gemini-3.8-flash", json={})
    d = usage._load()
    assert d["limits"] == {"gemini-3.8-flash": 20} and len(d["full"]) == 1


def test_cloud_time_is_added_up_over_every_start(monkeypatch):
    seen = []
    monkeypatch.setattr(usage, "_machine", lambda: seen[-1])
    for boot, cpu, up in (("a", 100, 600), ("a", 400, 1200), ("b", 50, 300), ("b", 150, 600)):
        seen.append((boot, cpu, up))
        got = left()
    c = usage._load()["cloud"]
    assert c["cpu"] == 550 and c["memory"] == pytest.approx(1800 / 3600 * 8) and got["bound"] == "cloud" and 20 < got["videos"] < 40
    seen.append(("c", 17000, 3600))
    assert left()["videos"] <= 1
    seen.append(("c", 19000, 3600))
    assert left()["videos"] == 0


def test_the_cloud_number_goes_down_with_every_video_as_well(monkeypatch):
    seen = [("a", 5000, 40000)]
    monkeypatch.setattr(usage, "_machine", lambda: seen[-1])
    said = [left()["videos"]]
    for n in range(6):  # short videos that cost next to nothing
        usage.video(usage.before())
        seen.append(("a", 5000 + 20 * n, 40000 + 60 * n))
        said.append(left()["videos"])
    assert all(a > b or a == b == 1 for a, b in zip(said, said[1:])) and said[-1] >= 1, said


def test_a_full_disk_costs_nobody_a_video(monkeypatch):
    monkeypatch.setattr(usage, "FILE", "\0/nowhere/x")
    monkeypatch.setattr(usage.os, "makedirs", lambda *a, **k: (_ for _ in ()).throw(OSError("full")))
    usage.answered("gemini-3.8-flash", KEYS[0])
