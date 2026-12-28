"""
REELIX — videos in small pieces.

A browser that plays a video, or jumps in it, asks for "everything from here on" and hangs up when it has enough. Behind the hosting's
network the server has sent many megabytes more by then, and all of them count towards the free data of the month. So a request
without an end gets a short piece, and the browser asks for the next one when it needs it.

A piece ends on a whole megabyte. A request that starts on one therefore goes on where a piece ended: that is a video being played,
and it gets a larger piece. Only browsers built on Chromium (Chrome, Edge, Samsung, Opera) are known to go on by themselves after a
short answer; Safari says where it wants to stop anyway, and the others get what they ask for.
"""

import os
import re
import subprocess
import threading

from services.audio import get_ffmpeg_bin, get_video_info

MB = 1024 * 1024
FIRST, NEXT = MB // 2, 4 * MB  # at least this much after a jump, and this much while playing
MEDIA = re.compile(r"\.(mp4|mov|webm|m4v|m4a|mp3|wav|aac|ogg)$", re.I)


def piece(start: int) -> int:
    """The last byte of the answer to a request that starts here."""
    if start and start % MB == 0:
        return start + NEXT - 1
    return -(-(start + FIRST) // MB) * MB - 1


class Pieces:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] == "GET" and not scope["path"].startswith("/exports/") and MEDIA.search(scope["path"]):
            head = dict(scope["headers"])
            open_end = re.fullmatch(rb"bytes=(\d+)-", head.get(b"range", b"").strip())
            if open_end and b"Chrome/" in head.get(b"user-agent", b""):
                start = int(open_end[1])
                scope = {**scope, "headers": [(k, b"bytes=%d-%d" % (start, piece(start)) if k == b"range" else v) for k, v in scope["headers"]]}
        await self.app(scope, receive, send)


_making = threading.Lock()


def strip(video: str, n: int):
    """
    Path of one image with `n` small pictures of a video next to each other, evenly spread over it. Made once per version of the
    video, from its key frames only: cuts have two or three of them every second. None when the video cannot be read.
    """
    if not MEDIA.search(video) or not os.path.isfile(video):
        return None
    n = min(80, max(8, n))
    out = f"{os.path.splitext(video)[0]}_strip{n}.jpg"
    with _making:
        if os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(video):
            return out
        part = f"{out}.part.jpg"
        try:
            seconds = max(0.1, float(get_video_info(video)["duration"]))
            subprocess.run([get_ffmpeg_bin(), "-v", "error", "-y", "-skip_frame", "nokey", "-i", video, "-an", "-frames:v", "1", "-q:v", "5",
                            "-vf", f"fps={n / seconds:.5f}:round=near,tpad=stop_mode=clone:stop={n},scale=-2:76,setsar=1,tile={n}x1", part],
                           check=True, capture_output=True, timeout=90)
            os.replace(part, out)
            return out
        except (subprocess.SubprocessError, OSError, KeyError, TypeError, ValueError):
            if os.path.exists(part):
                os.remove(part)
            return None
