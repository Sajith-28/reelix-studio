"""Cancel stops the work itself: AI requests, video tools and helper threads, and leaves no files behind."""

import os
import subprocess
import sys
import threading
import time

import pytest

from services import asr, jobs, llm, pipeline, stop


def until(test, seconds=4.0):
    end = time.monotonic() + seconds
    while not test() and time.monotonic() < end:
        time.sleep(0.02)
    return test()


def test_no_ai_request_goes_out_after_cancel(monkeypatch):
    sent, inside = [], threading.Event()

    def slow_post(url, **kw):
        sent.append(url)
        inside.set()
        time.sleep(3)
        raise asr.httpx.ConnectError("x")
    monkeypatch.setattr(asr.httpx, "post", slow_post)
    ended = threading.Event()

    def work(report):
        try:
            with stop.Pool(1) as pool:  # helper threads belong to the job as well
                pool.submit(asr.post_with_retry, "https://ai/one", attempts=5).result()
            asr.post_with_retry("https://ai/two")
        except Exception:
            asr.post_with_retry("https://ai/fallback")  # what the many fallbacks do
        finally:
            ended.set()
    jid = jobs.start(work)
    assert inside.wait(3)
    t = time.monotonic()
    assert jobs.cancel(jid)["status"] == "cancelled" and ended.wait(2)
    assert time.monotonic() - t < 1.0 and sent == ["https://ai/one"]  # the running request is not waited for
    assert jobs.get(jid)["status"] == "cancelled" and jobs.get(jid)["error"] is None


def test_cancel_reaches_the_choice_of_models(monkeypatch):
    asked, inside = [], threading.Event()

    def ask(model):
        asked.append(model)
        inside.set()
        stop.call(time.sleep, 3)
    done = threading.Event()

    def work(report):
        try:
            llm._first_answer(ask, ("a", "b", "c"), [], 0.5)
        finally:
            done.set()
    jid = jobs.start(work)
    assert inside.wait(3)
    jobs.cancel(jid)
    assert done.wait(1.5)
    time.sleep(0.7)
    assert asked == ["a"]


def test_cancel_ends_the_video_tool():
    seen = []

    def work(report):
        p = stop.watch(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"]))
        seen.append(p)
        p.wait()
        stop.check()
    jid = jobs.start(work)
    assert until(lambda: seen)
    jobs.cancel(jid)
    assert until(lambda: seen[0].poll() is not None) and jobs.get(jid)["status"] == "cancelled"


def test_a_queued_job_never_starts_and_a_finished_one_stays_finished():
    gate, ran = threading.Event(), []
    busy = [jobs.start(lambda r: gate.wait(5)) for _ in range(jobs.JOBS)]
    waiting = jobs.start(lambda r: (r("Working", 0.1), ran.append(1)))
    jobs.cancel(waiting)
    gate.set()
    assert until(lambda: all(jobs.get(b)["status"] == "done" for b in busy))
    time.sleep(0.2)
    assert not ran and jobs.cancel(busy[0])["status"] == "done" and jobs.cancel("nothing") is None


@pytest.fixture
def folders(tmp_path, monkeypatch):
    for n in ("UPLOADS", "PROJECTS", "TEMP"):
        (tmp_path / n).mkdir()
        monkeypatch.setattr(pipeline, n, str(tmp_path / n))
    return tmp_path


def test_a_cancelled_upload_leaves_nothing_behind(folders, monkeypatch):
    def half_way(report, job_id, *a):
        (folders / "UPLOADS" / f"cut_{job_id}_1.mp4").write_bytes(b"x")
        report("Transcribing every word", 0.1)
        raise stop.Stopped
    monkeypatch.setattr(pipeline, "_process", half_way)
    for name in ("video_aaaaaaaa1111.mp4", "video_bbbbbbbb2222.mp4"):
        (folders / "UPLOADS" / name).write_bytes(b"x")
    with pytest.raises(stop.Stopped):
        pipeline.process(lambda *a: None, "aaaaaaaa1111", "video_aaaaaaaa1111.mp4")
    assert os.listdir(folders / "UPLOADS") == ["video_bbbbbbbb2222.mp4"]  # somebody else's video stays


def test_a_project_that_was_worked_on_is_never_discarded(folders):
    pipeline.save({"job_id": "cccccccc3333", "saved": 1.0})
    (folders / "UPLOADS" / "video_cccccccc3333.mp4").write_bytes(b"x")
    assert pipeline.discard("cccccccc3333") is False and os.listdir(folders / "UPLOADS")
    pipeline.save({"job_id": "dddddddd4444"})
    assert pipeline.discard("dddddddd4444") is True
    with pytest.raises(ValueError):
        pipeline.discard("../../x")
