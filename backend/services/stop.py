"""
REELIX — cancelling a job for real: no further AI request goes out and the video tools end at once.

Every job has a flag (services/jobs.py). It follows the work into helper threads through Pool, so any step can ask whether it is
still wanted. Work without a flag, as in tests and tools, runs as if none of this existed.
"""

import contextvars
import contextlib
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

_flag = contextvars.ContextVar("reelix_stop", default=None)


class Stopped(BaseException):
    """Not an Exception on purpose: the many "AI trouble must not lose the edit" fallbacks may not catch it and carry on."""


class Flag:
    def __init__(self):
        self.event, self._running, self._lock = threading.Event(), set(), threading.Lock()

    def cancel(self):
        self.event.set()
        with self._lock:
            for p in self._running:
                p.kill()

    def watch(self, process):
        with self._lock:
            self._running = {p for p in self._running if p.poll() is None} | {process}
        if self.event.is_set():
            process.kill()


def use(flag):
    """From here on this thread works for `flag`."""
    _flag.set(flag)


def stopped() -> bool:
    f = _flag.get()
    return f is not None and f.event.is_set()


def check():
    f = _flag.get()
    if f is not None and f.event.is_set():
        raise Stopped


def sleep(seconds):
    f = _flag.get()
    if f is None:
        threading.Event().wait(seconds)
    else:
        f.event.wait(seconds)
        check()


@contextlib.contextmanager
def tidy(process, *leftovers):
    """Whatever happens inside, a cancelled job leaves no encoder running and no half-written file."""
    watch(process)
    try:
        yield process
        check()
    except BaseException:
        process.kill()
        process.wait()
        for path in leftovers:
            for _ in range(20):
                try:
                    os.remove(path)
                    break
                except FileNotFoundError:
                    break
                except OSError:  # Windows lets go of it a moment later
                    time.sleep(0.1)
        raise


def watch(process):
    """The process is ended when the job is cancelled."""
    if _flag.get() is not None:
        _flag.get().watch(process)
    return process


def call(fn, *args, **kw):
    """A web request that is not waited for any longer once the job is cancelled, and not even sent when it already is."""
    check()
    f = _flag.get()
    if f is None:
        return fn(*args, **kw)
    box, ready = {}, threading.Event()

    def run():
        try:
            box["out"] = fn(*args, **kw)
        except BaseException as e:
            box["error"] = e
        ready.set()
    threading.Thread(target=run, daemon=True).start()
    while not ready.wait(0.15):
        check()
    if "error" in box:
        raise box["error"]
    return box["out"]


class Pool(ThreadPoolExecutor):
    """Threads that know which job they work for."""

    def submit(self, fn, /, *args, **kw):
        return super().submit(contextvars.copy_context().run, fn, *args, **kw)
