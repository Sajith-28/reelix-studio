"""REELIX — in-memory background jobs with honest progress (one local user, no queue server needed)."""

import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor

_pool = ThreadPoolExecutor(2)  # ffmpeg and onnxruntime already use every core
_jobs, _lock = {}, threading.Lock()


def start(fn, *args, **kw) -> str:
    """Runs fn(report, *args, **kw); `report(stage, fraction)` updates what the UI shows."""
    jid = uuid.uuid4().hex[:12]
    with _lock:
        for old in [k for k, j in _jobs.items() if j["status"] != "running"][:-20]:
            del _jobs[old]
        _jobs[jid] = {"status": "running", "stage": "Queued", "progress": 0.0, "result": None, "error": None}
    job = _jobs[jid]

    def report(stage, progress):
        job.update(stage=stage, progress=round(max(0.0, min(1.0, float(progress))), 3))

    def run():
        try:
            job["result"] = fn(report, *args, **kw)
            job.update(status="done", progress=1.0)
        except Exception as e:
            traceback.print_exc()
            job.update(status="error", error=str(e) or type(e).__name__)

    _pool.submit(run)
    return jid


def get(jid):
    return _jobs.get(jid)


def running() -> int:
    with _lock:
        return sum(j["status"] == "running" for j in _jobs.values())
