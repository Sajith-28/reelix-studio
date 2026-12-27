"""The access code of the private studio, and videos that arrive in pieces."""

import json
import os
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

import main
from services import access


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "UPLOADS_DIR", str(tmp_path))
    return TestClient(main.app)


def test_a_pc_without_a_code_has_no_door(site, monkeypatch):
    monkeypatch.delenv("REELIX_ACCESS_CODE", raising=False)
    assert site.get("/api/jobs").status_code == 200


def test_nothing_is_given_without_the_pass(site, monkeypatch):
    monkeypatch.setenv("REELIX_ACCESS_CODE", "Abcd-efgh-2345")
    for path in ("/api/jobs", "/api/clients", "/api/projects", "/uploads/x.mp4", "/exports/x.mp4", "/docs", "/openapi.json"):
        assert site.get(path).status_code == 401, path
        assert site.get(path, params={"k": "wrong"}).status_code == 401, path
    refused = site.get("/api/jobs", headers={"Origin": "https://example.com"})
    assert refused.headers["access-control-allow-origin"] == "*"  # or the website could not tell a refusal from a dead server
    assert site.get("/api/door").json() == {"reelix": True, "open": False}
    assert site.get("/api/jobs", params={"k": access.the_pass()}).status_code == 200
    monkeypatch.setenv("REELIX_ACCESS_CODE", "abcdefgh2345")
    assert site.get("/api/door", params={"k": access.the_pass()}).json()["open"]  # capitals and dashes do not matter


def test_a_pass_ends_after_a_few_days(monkeypatch):
    monkeypatch.setenv("REELIX_ACCESS_CODE", "Abcd-efgh-2345")
    today = int(time.time() // 86400)
    assert [access.valid(access.the_pass(today + d)) for d in (-3, -2, 0, 1, 2)] == [False, True, True, True, False]
    assert not access.valid(f"{today}." + "0" * 64) and not access.valid(None) and not access.valid(f"{today}.é")


def test_the_website_lets_in_whom_it_should():
    """Sessions, passes and Google's signature: api/_door.js on its own, with keys made for the test."""
    out = subprocess.run(["node", os.path.join(os.path.dirname(__file__), "door_node.mjs")], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-1500:]
    monkey = json.loads(out.stdout)
    os.environ["REELIX_ACCESS_CODE"], before = "Abcd-efgh-2345", os.environ.get("REELIX_ACCESS_CODE")
    try:
        assert access.valid(monkey["pass"])  # both sides make the same one
    finally:
        os.environ.pop("REELIX_ACCESS_CODE") if before is None else os.environ.update(REELIX_ACCESS_CODE=before)


def test_the_open_server_asks_the_website(site, monkeypatch):
    monkeypatch.delenv("REELIX_ACCESS_CODE", raising=False)
    monkeypatch.setenv("RENDER", "true")
    access._asked.clear()
    good, asked = f"{int(time.time() // 86400)}." + "a" * 64, []

    class Answer:
        def __init__(self, is_open):
            self.is_open = is_open

        def raise_for_status(self):
            return self

        def json(self):
            return {"open": self.is_open}

    def get(url, params, timeout):
        asked.append(params["check"])
        return Answer(params["check"] == good)
    monkeypatch.setattr(access.httpx, "get", get)
    assert site.get("/api/jobs").status_code == site.get("/exports/x.mp4").status_code == site.get("/api/jobs", params={"k": "nonsense"}).status_code == 401
    assert [site.get("/api/jobs", params={"k": good}).status_code for _ in range(3)] == [200] * 3 and site.get("/health").status_code == 200
    assert asked == ["", good]  # remembered, and nonsense is never passed on

    def dead(*a, **k):
        raise access.httpx.ConnectError("no")
    monkeypatch.setattr(access.httpx, "get", dead)
    access._asked[good] = (True, 0)
    assert site.get("/api/jobs", params={"k": good}).status_code == 200 and site.get("/api/jobs", params={"k": good[:-1] + "b"}).status_code == 401
    access._asked.clear()


def test_pieces_in_any_order_make_the_whole_video(site, tmp_path, monkeypatch):
    monkeypatch.delenv("REELIX_ACCESS_CODE", raising=False)
    monkeypatch.setattr(main, "key_status", lambda: {"speech_ready": True})
    asked = []
    monkeypatch.setattr(main.jobs, "start", lambda fn, *a: asked.append(a) or "job1")
    data, uid = bytes(range(256)) * 40, "a" * 32
    for at in (4000, 0, 8000, 4000):  # one arrives twice
        assert site.post(f"/api/upload-part/{uid}", params={"offset": at}, content=data[at:at + 4000]).status_code == 200
    short = site.post("/api/process-video", data={"uploaded": uid, "filename": "a.mov", "size": len(data) + 1})
    assert short.status_code == 400 and "completely" in short.json()["detail"]
    assert site.post("/api/process-video", data={"uploaded": uid, "filename": "../x/a.mov", "size": len(data)}).json() == {"job": "job1"}
    assert (tmp_path / asked[0][1]).read_bytes() == data and asked[0][1].endswith(".mov") and asked[0][2] == "a.mov"
    assert site.post("/api/upload-part/..%2Fevil", params={"offset": 0}, content=b"x").status_code in (400, 404)
    assert site.post("/api/process-video", data={}).status_code == 400
