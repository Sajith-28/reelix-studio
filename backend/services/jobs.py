"""REELIX — in-memory background jobs with honest progress (one local user, no queue server needed)."""

import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor

from services import stop
from services.host import JOBS

_pool = ThreadPoolExecutor(JOBS)
_jobs, _flags, _lock = {}, {}, threading.Lock()


def start(fn, *args, **kw) -> str:
    """Runs fn(report, *args, **kw); `report(stage, fraction)` updates what the UI shows."""
    jid = uuid.uuid4().hex[:12]
    with _lock:
        for old in [k for k, j in _jobs.items() if j["status"] != "running"][:-20]:
            del _jobs[old]
            _flags.pop(old, None)
        _jobs[jid] = {"status": "running", "stage": "Queued", "progress": 0.0, "result": None, "error": None}
        flag = _flags[jid] = stop.Flag()
    job = _jobs[jid]

    def report(stage, progress):
        stop.check()
        job.update(stage=stage, progress=round(max(0.0, min(1.0, float(progress))), 3))

    def run():
        stop.use(flag)
        try:
            out = fn(report, *args, **kw)
            with _lock:
                if job["status"] == "running":
                    job.update(result=out, status="done", progress=1.0)
        except stop.Stopped:
            pass  # cancel() has said so already
        except Exception as e:
            if job["status"] == "running":
                traceback.print_exc()
                job.update(status="error", error=str(e) or type(e).__name__)
        finally:
            stop.use(None)

    _pool.submit(run)
    return jid


def cancel(jid):
    """Ends a job at once. Returns the job as it is then: "cancelled", or "done" when it was quicker."""
    job = _jobs.get(jid)
    if job:
        with _lock:
            running_now = job["status"] == "running"
            if running_now:
                job.update(status="cancelled", stage="Cancelled")
        if running_now:
            _flags[jid].cancel()
    return job


def get(jid):
    return _jobs.get(jid)


def running() -> int:
    with _lock:
        return sum(j["status"] == "running" for j in _jobs.values())
