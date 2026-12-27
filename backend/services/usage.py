"""
REELIX — how many more videos can be made today.

Free AI models have a daily limit for every key, and the online studio has a share of cloud time per month. Every request that was answered
is counted here, and when Google says that a limit is reached, the number it names is taken over. What one video needs is measured on the
videos that were made before. The result stays an estimate: the same keys can be in use on another computer, which only shows when Google
refuses. Kept in one small file next to the projects. No key is written down, only a short mark of it.
"""

import hashlib
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

FILE = os.path.join(os.path.dirname(__file__), "..", "projects", "_usage.list")
DAILY = {"gemini-3.5-flash-lite": 500, "gemini-transcribe-1": 300}  # requests a day for each free key, until Google names another number
USUAL = 20
CROWDED = {"gemini-3.8-flash": 0.5, "gemini-4-hydrogen": 0.5}  # often too busy to answer: only a part of their requests can be counted on
STEADY = "gemini-3.6-flash"  # reviews takes and does the small text jobs; the lighter model can do those as well
FIRST = {"review": 2.5, "small": 6.0}  # requests of a first video, before anything was measured
CLOUD = {"cpu": 5 * 3600.0, "memory": 420.0}  # the free share a month: seconds of processor, GB times hours
FIRST_CLOUD = 1 / 35  # what a video takes of it until that was measured
_lock = threading.RLock()


def _google_day(now=None):
    """Google starts counting anew at midnight in California: (name of its day, when the next one starts)."""
    try:
        there = datetime.fromtimestamp(now or time.time(), ZoneInfo("America/Los_Angeles"))
    except Exception:  # Windows without the time zone data: winter time is close enough
        there = datetime.fromtimestamp(now or time.time(), timezone(timedelta(hours=-8)))
    following = (there + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return there.strftime("%Y-%m-%d"), following.timestamp()


def _month():
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _load():
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    day = _google_day()[0]
    if data.get("day") != day:
        data = {**data, "day": day, "used": {}, "full": {}, "made": 0, "told": None}
    data.setdefault("limits", {})
    data.setdefault("needs", [])
    if (data.get("cloud") or {}).get("month") != _month():
        data["cloud"] = {"month": _month(), "cpu": 0.0, "memory": 0.0, "videos": 0, "seen": {}}
    return data


def _change(fn):
    """Changes the file under the lock. Counting must never cost anybody a video, so trouble with the disk is let go."""
    with _lock:
        try:
            data = _load()
            fn(data)
            os.makedirs(os.path.dirname(FILE), exist_ok=True)
            with open(FILE + ".tmp", "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(FILE + ".tmp", FILE)
        except OSError as e:
            print(f"[usage] not counted: {e}")


def _mark(key):
    return hashlib.sha256(key.encode()).hexdigest()[:8]


def answered(model, key):
    """One request that Google answered."""
    def add(d):
        k = f"{model} {_mark(key)}"
        d["used"][k] = d["used"].get(k, 0) + 1
    _change(add)


def full(model, key, limit=None):
    """Google says this key is used up for this model today; `limit`: the number it named."""
    def note(d):
        d["full"][f"{model} {_mark(key)}"] = True
        if limit is not None:
            d["limits"][model] = limit
    _change(note)


# ── what one video needs ──
_asked = {"review": 0, "small": 0}


def asked(kind):
    with _lock:
        _asked[kind] += 1


def before():
    with _lock:
        return dict(_asked)


def video(was):
    """A video is finished; `was` = before() at its start."""
    need = {k: max(0, _asked[k] - was[k]) for k in _asked}

    def add(d):
        d["made"] += 1
        d["cloud"]["videos"] += 1
        if need["review"]:
            d["needs"] = [*d["needs"], {**need, "review": max(2, need["review"])}][-12:]  # two models are always asked at once; the slower answer is not waited for
    _change(add)


# ── cloud time ──
def _machine():
    """(which start of the machine, seconds of processor since then, seconds it is up); None on a PC, where nothing is counted."""
    if not os.getenv("REELIX_ACCESS_CODE"):
        return None
    try:
        with open("/proc/sys/kernel/random/boot_id") as f:
            boot = f.read().strip()[:8]
        with open("/proc/stat") as f:
            busy = [int(x) for x in f.readline().split()[1:9]]
        with open("/proc/uptime") as f:
            up = float(f.read().split()[0])
        return boot, (sum(busy) - busy[3] - busy[4]) / os.sysconf("SC_CLK_TCK"), up
    except (OSError, ValueError, IndexError, AttributeError):
        return None


def clock():
    """Adds the time since the last look to this month's."""
    now = _machine()
    if not now:
        return
    boot, cpu, up = now

    def add(d):
        c = d["cloud"]
        old_cpu, old_up = c["seen"].get(boot, (0.0, 0.0))
        c["cpu"] += max(0.0, cpu - old_cpu)
        c["memory"] += max(0.0, up - old_up) / 3600 * float(os.getenv("REELIX_MEMORY_GB", "8"))
        c["seen"] = {boot: (cpu, up)}
    _change(add)


# ── the answer ──
def left(strong, keys):
    """
    {videos: how many more today, best: how many the strong AI models are good for, made, resets: ms, bound: "ai" or "cloud", cloud}.
    `strong`: the models that find bloopers well; `keys`: the Gemini keys.
    """
    clock()
    with _lock:
        d = _load()

    def rest(model, key):
        k = f"{model} {_mark(key)}"
        return 0 if d["full"].get(k) else max(0, d["limits"].get(model, DAILY.get(model, USUAL)) - d["used"].get(k, 0))
    steady = sum(rest(STEADY, k) for k in keys) if STEADY in strong else 0
    others = sum(rest(m, k) * CROWDED.get(m, 1) for m in strong if m != STEADY for k in keys)
    past = d["needs"]
    review, small = ((3 * FIRST[k] + sum(n[k] for n in past)) / (3 + len(past)) for k in ("review", "small"))
    both = (steady + others) / (review + small)
    best = int(both if both * small <= steady else others / review)
    # Nobody understands a number that grows by making a video: it goes down by one for each, or by more when the AI is nearly used up
    told = d.get("told")
    if told and best and told[0] - (d["made"] - told[1]) >= 3:
        best = min(best, told[0] - (d["made"] - told[1]))
    if told != [best, d["made"]]:
        _change(lambda x: x.update(told=[best, x["made"]]))
    out = {"videos": best, "best": best, "made": d["made"], "resets": int(_google_day()[1] * 1000), "bound": "ai", "cloud": None}
    if _machine():
        c = d["cloud"]
        share = min(1.0, max(c["cpu"] / CLOUD["cpu"], c["memory"] / CLOUD["memory"]))
        each = (3 * FIRST_CLOUD + share) / (3 + c["videos"])
        more = int((1 - share) / each)
        said = c.get("told")  # as above: down with every video, never up
        if said and more and said[0] - (c["videos"] - said[1]) >= 3:
            more = min(more, said[0] - (c["videos"] - said[1]))
        if said != [more, c["videos"]]:
            _change(lambda x: x["cloud"].update(told=[more, x["cloud"]["videos"]]))
        out["cloud"] = {"used": round(share, 3), "videos": more}
        if more < best:
            out.update(videos=more, bound="cloud")
    return out
