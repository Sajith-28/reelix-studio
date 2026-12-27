"""
REELIX — the access code of the private online studio.

The studio holds client files, recordings and finished videos, so every request to it needs a pass, which the website gets
in exchange for the access code (api/studio.js makes the same pass). Without REELIX_ACCESS_CODE, as on a PC, there is no door.
"""

import hashlib
import hmac
import json
import os
import re
from urllib.parse import parse_qs

OPEN = {"/api/door"}


def the_pass() -> str:
    code = re.sub(r"[^a-z0-9]", "", os.getenv("REELIX_ACCESS_CODE", "").lower())
    return hmac.new(code.encode(), b"reelix studio", hashlib.sha256).hexdigest() if code else ""


def valid(given) -> bool:
    real = the_pass()
    return not real or hmac.compare_digest((given or "").encode(), real.encode())


class Door:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        given = parse_qs(scope.get("query_string", b"").decode("latin-1")).get("k", [""])[0]
        if scope["path"] in OPEN or valid(given):
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        body = json.dumps({"detail": "This needs the access code."}).encode()
        await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
