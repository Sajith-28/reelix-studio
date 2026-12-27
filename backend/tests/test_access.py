"""The access code of the private studio, and videos that arrive in pieces."""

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


def test_the_website_makes_the_same_pass(monkeypatch):
    monkeypatch.setenv("REELIX_ACCESS_CODE", "Abcd-efgh-2345")
    # createHmac('sha256', 'abcdefgh2345').update('reelix studio') in api/studio.js
    import hashlib
    import hmac
    assert access.the_pass() == hmac.new(b"abcdefgh2345", b"reelix studio", hashlib.sha256).hexdigest()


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
