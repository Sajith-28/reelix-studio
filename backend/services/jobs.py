"""
REELIX — background jobs

Processing and rendering take longer than a browser or proxy will hold one
request open, so they run on worker threads and the client polls for progress.
State lives in this process: run a single uvicorn worker.
"""

import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor

_jobs: dict = {}
_lock = threading.Lock()
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="reelix-job")
KEEP_SECONDS = 3600


class UserError(RuntimeError):
    """A failure whose message is written for the person using the app."""


def start(work) -> str:
    """Runs work(progress) in the background; progress(percent, stage) reports real progress."""
    job_id = uuid.uuid4().hex[:12]
    with _lock:
        now = time.time()
        for old in [k for k, j in _jobs.items() if j["status"] in ("done", "error") and now - j["at"] > KEEP_SECONDS]:
            del _jobs[old]
        _jobs[job_id] = {"status": "running", "percent": 0, "stage": "Waiting to start", "at": now}

    def update(**fields):
        with _lock:
            _jobs[job_id].update(fields, at=time.time())

    def run():
        try:
            result = work(lambda percent, stage: update(percent=int(percent), stage=stage))
            update(status="done", percent=100, stage="Done", result=result)
        except Exception as exc:
            if not isinstance(exc, UserError):
                traceback.print_exc()
            update(status="error", error=str(exc) or type(exc).__name__)

    _pool.submit(run)
    return job_id


def get(job_id: str) -> dict | None:
    with _lock:
        job = _jobs.get(job_id)
        return {k: v for k, v in job.items() if k != "at"} if job else None
