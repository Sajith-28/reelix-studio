"""
REELIX — the door of the servers on the internet.

The studio holds client files, recordings and finished videos, so every request to it needs a pass, which the website gives to a
device that signed in (api/_door.js makes the same passes; they are good for a few days). The studio knows the secret they are made
with, REELIX_ACCESS_CODE. The open server on Render does not: it asks the website whether a pass is good. On a PC there is no door.
"""

import asyncio
import hashlib
import hmac
import json
import os
import re
import time
from urllib.parse import parse_qs

import httpx

OPEN = {"/api/door", "/health"}
DAY = 86400
SITE = os.getenv("REELIX_SITE", "https://reelix-studio-gamma.vercel.app")
_asked = {}  # pass: (good, until when that is believed)


def _secret() -> str:
    return re.sub(r"[^a-z0-9]", "", os.getenv("REELIX_ACCESS_CODE", "").lower())


def the_pass(day=None) -> str:
    code, day = _secret(), int(time.time() // DAY) if day is None else day
    return f"{day}." + hmac.new(code.encode(), f"reelix studio {day}".encode(), hashlib.sha256).hexdigest() if code else ""


def _asks() -> bool:
    return not _secret() and bool(os.getenv("RENDER"))


def _ask(given) -> bool:
    """The website's word on a pass, remembered for a while. Without an answer the door stays shut."""
    given = given if re.fullmatch(r"\d{5}\.[0-9a-f]{64}", given or "") else ""
    now = time.time()
    if given in _asked and _asked[given][1] > now:
        return _asked[given][0]
    try:
        good, long = httpx.get(f"{SITE}/api/studio", params={"check": given}, timeout=10).raise_for_status().json().get("open") is True, 600
    except (httpx.HTTPError, ValueError, AttributeError):
        good, long = _asked.get(given, (False, 0))[0], 15  # what was good a moment ago is not thrown out by a hiccup
    if len(_asked) > 500:
        _asked.clear()
    _asked[given] = (good, now + (long if good else min(long, 60)))
    return good


def valid(given) -> bool:
    if _asks():
        return _ask(given)
    if not _secret():
        return True
    day = re.fullmatch(r"(\d{5})\.[0-9a-f]{64}", given or "")
    today = int(time.time() // DAY)
    return bool(day) and today - 2 <= int(day[1]) <= today + 1 and hmac.compare_digest(given, the_pass(int(day[1])))


class Door:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        given = parse_qs(scope.get("query_string", b"").decode("latin-1")).get("k", [""])[0]
        if scope["path"] in OPEN or (await asyncio.to_thread(valid, given) if _asks() else valid(given)):
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        body = json.dumps({"detail": "Please sign in first."}).encode()
        await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
