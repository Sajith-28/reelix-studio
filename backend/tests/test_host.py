"""The small-server mode, and finished videos that download from another address."""

import os
import subprocess
import sys

from fastapi.testclient import TestClient

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def told(code, **env):
    clean = {k: v for k, v in os.environ.items() if k not in ("RENDER", "REELIX_SMALL")}
    return subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env={**clean, **env}, capture_output=True, text=True, check=True).stdout.split()


def test_only_the_small_server_lowers_quality():
    code = "from services import host; print(host.SMALL, host.MAX_LONG_SIDE, host.JOBS, *host.h264('fast', 18))"
    assert told(code) == ["False", "1920", "2", "-c:v", "libx264", "-preset", "fast", "-crf", "18"]
    assert told(code, RENDER="true")[:3] == ["True", "1280", "1"]
    assert told(code, RENDER="true", REELIX_SMALL="0")[0] == "False"


def test_visitors_do_not_see_each_others_projects():
    code = "import main; main.pipeline.projects = lambda: ['x']; print(len(main.saved_projects()))"
    assert told(code, RENDER="true") == ["0"]
    assert told(code) == ["1"]


def test_exports_are_downloads(tmp_path):
    from fastapi import FastAPI
    import main
    (tmp_path / "a.mp4").write_bytes(b"video")
    app = FastAPI()
    app.mount("/exports", main.Downloads(directory=str(tmp_path)))
    res = TestClient(app).get("/exports/a.mp4")
    assert res.content == b"video" and res.headers["content-disposition"] == 'attachment; filename="a.mp4"'
