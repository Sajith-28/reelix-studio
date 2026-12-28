"""
REELIX — FastAPI Backend
AI Video Captioning, Translation & Studio Editor API
"""

import base64
import json
import os
import re
import shutil
import time
import uuid
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

# Ensure FFmpeg / FFprobe in venv/bin is in PATH
venv_bin = os.path.join(os.path.dirname(__file__), "venv", "bin")
if os.path.exists(venv_bin) and venv_bin not in os.environ.get("PATH", ""):
    os.environ["PATH"] = f"{venv_bin}:{os.environ.get('PATH', '')}"

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from services import access, clients, host, inserts, jobs, pictures, pieces, pipeline, roto
from services.audio import get_video_info
from services.keys import key_status
from services.rendering import render_captioned_video
from services.srt import generate_srt_content

app = FastAPI(title="REELIX API", version="2.0.0")

app.add_middleware(pieces.Pieces)  # videos go out in small pieces, so little of the free data is wasted
app.add_middleware(access.Door)  # inside CORS, so the website can read a refusal too

# CORS setup — allow any origin for cross-device access
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["*"],
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")
TEMP_DIR = os.path.join(BASE_DIR, "temp")
EXPORTS_DIR = os.path.join(BASE_DIR, "exports")

for d in (UPLOADS_DIR, TEMP_DIR, EXPORTS_DIR):
    os.makedirs(d, exist_ok=True)

app.mount("/uploads", StaticFiles(directory=UPLOADS_DIR), name="uploads")


@app.get("/api/strip/{name}")
def film_strip(name: str, n: int = 40):
    """The small pictures along the video's track, `n` of them side by side in one image, so that no page has to load the video for them."""
    path = pieces.strip(os.path.join(UPLOADS_DIR, os.path.basename(name)), n)
    if not path:
        raise HTTPException(status_code=404, detail="No pictures for this video.")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


class Downloads(StaticFiles):
    """Finished videos are saved, not played: browsers ignore a link's `download` when the file is on another address than the page."""

    def file_response(self, full_path, *args, **kw):
        res = super().file_response(full_path, *args, **kw)
        res.headers["Content-Disposition"] = f'attachment; filename="{os.path.basename(full_path)}"'
        return res


app.mount("/exports", Downloads(directory=EXPORTS_DIR), name="exports")


@app.get("/")
def root():
    return {
        "status": "online",
        "service": "REELIX Studio Backend API",
        "docs": "/docs",
        "frontend": "http://localhost:5173",
    }


@app.get("/api/door")
def door(k: str = ""):
    """Whether this server is up and the pass of this device is right; the only answer given without one."""
    return {"reelix": True, "open": access.valid(k)}


@app.get("/health")
def health():
    return {"status": "ok", "service": "REELIX Studio API", "version": "2.0.0"}


from services.groq_client import get_groq_api_key, get_groq_client


@app.get("/api/diag")
def diagnostics():
    import socket
    key = get_groq_api_key()
    dns_ok = False
    dns_err = None
    try:
        socket.getaddrinfo("api.groq.com", 443)
        dns_ok = True
    except Exception as exc:
        dns_err = str(exc)

    groq_ok = False
    groq_err = None
    if key and dns_ok:
        try:
            client = get_groq_client(timeout=15.0)
            client.models.list()
            groq_ok = True
        except Exception as exc:
            cause = getattr(exc, "__cause__", None) or getattr(exc, "__context__", None)
            groq_err = f"{type(exc).__name__}: {str(exc)} (cause: {cause})"

    return {
        "status": "online",
        "has_groq_key": bool(key),
        "groq_key_prefix": key[:7] + "..." if len(key) > 7 else "unset",
        "groq_key_len": len(key),
        "dns_groq_ok": dns_ok,
        "dns_error": dns_err,
        "groq_api_ok": groq_ok,
        "groq_api_error": groq_err,
    }


@app.get("/api/engines")
def engines():
    """Which AI engines have a key (booleans only, never the keys)."""
    return key_status()


@app.get("/api/left")
def videos_left():
    """About how many more videos can be made today; null where that cannot be said."""
    from services import keys, llm, usage
    return None if host.SMALL or not keys.gemini_keys() else usage.left(llm.STRONG, keys.gemini_keys())


@app.get("/api/projects")
def saved_projects():
    """Projects that can still be opened, because their video is in the uploads folder."""
    # Online, this list would show every visitor the videos of everybody else.
    return [] if host.SMALL else pipeline.projects()


@app.get("/api/projects/{job_id}/thumb")
def project_thumb(job_id: str):
    try:
        path = pipeline.thumbnail(job_id)
    except ValueError:
        path = None
    if not path:
        raise HTTPException(status_code=404, detail="No picture.")
    return FileResponse(path, media_type="image/jpeg")


@app.post("/api/projects/{job_id}/open")
def open_project(job_id: str):
    """Returns {"job"}; its result is the project as the editor left it."""
    return {"job": jobs.start(pipeline.reopen, job_id)}


class SavedEdits(BaseModel):
    video: str = ""
    plan: list | None = None
    options: dict | None = None
    captions: list | None = None
    style: dict | None = None
    name: str | None = None
    clips: list | None = None
    splits: list | None = None
    sound: list | None = None
    lines: int | None = None
    rows: dict | None = None
    pictures: list | None = None
    audio: list | None = None


@app.post("/api/projects/{job_id}/save")
def save_project_edits(job_id: str, req: SavedEdits):
    try:
        return pipeline.save_edits(job_id, req.model_dump(exclude={"video"}), req.video)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/api/jobs")
def running_jobs():
    """How much is being worked on right now, so nobody restarts the server in the middle of it."""
    return {"running": jobs.running()}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="The server was restarted while this was running. Please try again.")
    return job


_uploads = {}  # upload job → project it makes


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    """Ends a job: no more AI requests, no more rendering. An upload that was just finished is removed again."""
    job = jobs.cancel(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="This job is not running any more.")
    if job["status"] == "done" and job_id in _uploads:
        pipeline.discard(_uploads[job_id])
    return {"status": job["status"]}


@app.post("/api/projects/{job_id}/discard")
def discard_project(job_id: str):
    """Removes a project that was cancelled while it was being made. One that was already worked on stays."""
    try:
        return {"removed": pipeline.discard(job_id)}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.post("/api/projects/{job_id}/delete")
def delete_project(job_id: str):
    """Removes a project and its files for good. The page asks before it calls this."""
    try:
        return {"removed": pipeline.delete(job_id)}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".mts", ".3gp"}


def part_file(upload_id: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{32}", upload_id):
        raise HTTPException(status_code=400, detail="Unknown upload.")
    return os.path.join(UPLOADS_DIR, f"part_{upload_id}")


@app.post("/api/upload-part/{upload_id}")
async def upload_part(upload_id: str, offset: int, request: Request):
    """One piece of a big video at its place in the file. A piece that got lost on the way can simply be sent again."""
    path = part_file(upload_id)
    if offset < 0 or offset > 20_000_000_000:
        raise HTTPException(status_code=400, detail="Unknown place in the file.")
    with open(os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)), "r+b") as out:
        out.seek(offset)
        async for piece in request.stream():
            out.write(piece)
    return {"ok": True}


@app.post("/api/upload-part/{upload_id}/drop")
def drop_parts(upload_id: str):
    """The upload was cancelled."""
    try:
        os.remove(part_file(upload_id))
    except OSError:
        pass  # nothing arrived yet, or a last piece is still being written: forget_old_parts() takes it
    return {"ok": True}


def arrived(upload_id: str, size: int) -> str:
    """The file that was sent in pieces, once all of it is there."""
    path = part_file(upload_id)
    if not os.path.isfile(path) or (size and os.path.getsize(path) != size):
        raise HTTPException(status_code=400, detail="The upload did not arrive completely. Please try again.")
    forget_old_parts()
    return path


def forget_old_parts():
    for name in os.listdir(UPLOADS_DIR):
        path = os.path.join(UPLOADS_DIR, name)
        try:
            if re.fullmatch(r"part_[0-9a-f]{32}(\.\w{2,5})?", name) and time.time() - os.path.getmtime(path) > 86400:
                os.remove(path)
        except OSError:
            pass


@app.post("/api/process-video")
def process_video(
    file: UploadFile | None = File(None),
    uploaded: str = Form(""),
    filename: str = Form(""),
    size: int = Form(0),
    spoken_language: str = Form("Tamil"),
    target_language: str = Form("Tanglish"),
    settings: str = Form("{}"),
    keyterms: str = Form(""),
    client: str = Form(""),
):
    """Saves the upload and starts transcription + rough cut. Returns {"job"}; poll /api/jobs/{job}."""
    if not key_status()["speech_ready"]:
        raise HTTPException(status_code=400, detail="No speech API key found. Add SARVAM_API_KEY, GEMINI_API_KEY or "
                                                    "GROQ_API_KEY to the .env file, then try again.")
    if not file and not uploaded:
        raise HTTPException(status_code=400, detail="Choose a video first.")
    filename = os.path.basename((file.filename if file else filename) or "video.mp4")
    ext = os.path.splitext(filename)[1].lower() or ".mp4"
    if ext not in VIDEO_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"{ext} files are not supported.")
    try:
        options = json.loads(settings or "{}")
    except ValueError:
        options = {}
    project_id = uuid.uuid4().hex[:12]
    source = f"video_{project_id}{ext}"
    if file:
        with open(os.path.join(UPLOADS_DIR, source), "wb") as out:
            shutil.copyfileobj(file.file, out, 1024 * 1024)
    else:
        os.replace(arrived(uploaded, size), os.path.join(UPLOADS_DIR, source))
    terms = [t.strip()[:64] for t in keyterms.split(",") if t.strip()]
    if client:
        try:
            pack = clients.load(client)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        terms = [*pack.get("keyterms", []), *terms]
        spoken_language, target_language = pack.get("spoken", spoken_language), pack.get("target", target_language)
    job = jobs.start(pipeline.process, project_id, source, filename,
                              spoken_language, target_language, options if isinstance(options, dict) else {}, terms, client or None)
    _uploads[job] = project_id
    return {"job": job}


class RecutRequest(BaseModel):
    job_id: str
    captions: list
    enabled: dict = {}
    overrides: dict = {}
    settings: dict | None = None
    clips: list | None = None
    order: list | None = None
    joins: list | None = None  # transitions: [[frame of the clip that comes in, kind, frames]]
    moves: list | None = None  # animations: [[frame of the clip, "in" or "out", kind, frames]]
    splits: list | None = None  # frames where the editor cut a clip in two
    plan: list | None = None
    options: dict | None = None
    pictures: list | None = None
    audio: list | None = None
    exact: bool = False  # the captions and times belong to the wanted cut already: a step back

    def edits(self):
        return self.model_dump(exclude={"job_id", "captions", "files", "at", "first", "last", "how"})


@app.post("/api/recut")
def recut(req: RecutRequest):
    return {"job": jobs.start(pipeline.recut, req.job_id, req.captions, req.edits())}


class LineRequest(RecutRequest):
    files: list[dict]  # {"uploaded", "size", "name"} from this device, or {"file", "client", "name"} that was used before
    at: float | None = None


@app.post("/api/line/add")
def add_to_line(req: LineRequest):
    """Puts videos and photos on the main line: the video gets longer. Returns {"job"}; its result is the project."""
    files = []
    for f in req.files[:20]:
        name = os.path.basename(str(f.get("name") or "video"))
        if f.get("uploaded"):
            path = arrived(str(f["uploaded"]), int(f.get("size") or 0))
            ext = os.path.splitext(name)[1].lower()
            if ext not in VIDEO_EXTENSIONS | {".jpg", ".jpeg", ".png", ".webp"}:
                os.remove(path)
                raise HTTPException(status_code=400, detail=f"{ext or 'This kind of'} file cannot go on the main line. Use a video or a photo.")
            named = f"{path}{ext}"
            os.replace(path, named)
            files.append({"path": named, "name": os.path.splitext(name)[0]})
        else:
            path = clients.media_path(picture_pack(req.job_id, str(f.get("client") or "")), str(f.get("file") or ""))
            if not path:
                raise HTTPException(status_code=404, detail="That file is not there any more.")
            files.append({"path": path, "name": os.path.splitext(name)[0], "copy": True, "from": f.get("from"), "to": f.get("to")})
    if not files:
        raise HTTPException(status_code=400, detail="Choose a video or a photo first.")
    return {"job": jobs.start(pipeline.add_to_line, req.job_id, files, req.at, req.captions, req.edits())}


class TreatRequest(RecutRequest):
    first: int
    last: int
    how: dict = {}  # speed, zoom, x, y, colour, fade_in, fade_out


@app.post("/api/line/treat")
def treat_clip(req: TreatRequest):
    """Another speed, zoom, colour or fade for a clip of the main line. Returns {"job"}; its result is the project."""
    return {"job": jobs.start(pipeline.treat, req.job_id, req.first, req.last, req.how, req.captions, req.edits())}


class CoverRequest(BaseModel):
    job_id: str
    t: float
    captions: list = []
    style: dict = {}
    plan: list | None = None
    options: dict | None = None
    pictures: list | None = None


@app.post("/api/cover")
def cover(req: CoverRequest):
    """The picture at one moment, finished and in full size. Returns {"job"}; its result is {"url"}."""
    return {"job": jobs.start(pipeline.cover, req.job_id, req.t, EXPORTS_DIR, req.captions, req.style, req.plan, req.options, req.pictures)}


# ───────────── the editor's own templates: kept with the projects, so every device has them ─────────────

TEMPLATES = os.path.join(pipeline.PROJECTS, "_templates.list")


def own_templates():
    try:
        with open(TEMPLATES, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def keep_templates(rows):
    os.makedirs(os.path.dirname(TEMPLATES), exist_ok=True)
    with open(TEMPLATES + ".tmp", "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False)
    os.replace(TEMPLATES + ".tmp", TEMPLATES)
    return rows


class OwnTemplate(BaseModel):
    name: str
    style: dict


@app.get("/api/templates")
def list_templates():
    return [] if host.SMALL else own_templates()


@app.post("/api/templates")
def add_template(req: OwnTemplate):
    """Keeps a style under a name. The same name again replaces it."""
    name = req.name.strip()[:40]
    if host.SMALL or not name or len(json.dumps(req.style)) > 20000:
        raise HTTPException(status_code=400, detail="Give your template a name first." if not name else "Templates cannot be kept here. Unlock the studio with your password first.")
    rows = [t for t in own_templates() if t["name"].lower() != name.lower()]
    return keep_templates([{"id": f"own_{uuid.uuid4().hex[:8]}", "name": name, "style": req.style}, *rows][:100])


@app.post("/api/templates/{template_id}/delete")
def delete_template(template_id: str):
    return [] if host.SMALL else keep_templates([t for t in own_templates() if t["id"] != template_id])


class LiftRequest(BaseModel):
    job_id: str
    client: str = ""
    first: int
    last: int
    name: str = ""


@app.post("/api/line/lift")
def lift_clip(req: LiftRequest):
    """A clip of the main line as a file for another video line. Returns {"job"}; its result is like that of an uploaded picture."""
    return {"job": jobs.start(pipeline.lift, req.job_id, req.client, req.first, req.last, req.name[:40])}


class ClipCaptionsRequest(BaseModel):
    job_id: str
    first: int
    last: int
    captions: list = []


@app.post("/api/line/captions")
def clip_captions(req: ClipCaptionsRequest):
    """Captions for one clip of the main line. Returns {"job"}; its result is {"captions", "new", "transcript", "recordings"}."""
    return {"job": jobs.start(pipeline.clip_captions, req.job_id, req.first, req.last, req.captions)}


class RegroupRequest(BaseModel):
    job_id: str
    captions: list


@app.post("/api/regroup")
def regroup(req: RegroupRequest):
    """Groups existing captions by meaning. Returns {"job"}; its result is {"captions"}."""
    return {"job": jobs.start(pipeline.regroup, req.job_id, req.captions)}


@app.get("/api/clients")
def list_clients():
    return clients.all_clients()


class ClientRender(BaseModel):
    job_id: str
    plan: list
    options: dict = {}
    quality: str = "draft"
    sound: list = []
    audio: list = []


@app.post("/api/client-render")
def client_render(req: ClientRender):
    """Saves the title plan and renders the client edit: a quick draft for the editor, or the full export."""
    full = req.quality in ("full", "4k")
    return {"job": jobs.start(pipeline.client_render, req.job_id, req.plan, req.options, full, EXPORTS_DIR if full else UPLOADS_DIR, req.quality, req.sound, req.audio)}


@app.get("/api/clients/{client}/looks")
def client_looks(client: str):
    """The looks a client's titles can wear; the first one is the client's own."""
    from services import title_looks
    try:
        clients.load(client)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return title_looks.names()


@app.get("/api/clients/{client}/looks/{name}.png")
def client_look(client: str, name: str):
    """What a look looks like, drawn by the exporter itself."""
    from services import compositor, title_looks
    if name not in title_looks.LOOKS:
        raise HTTPException(status_code=404, detail="Unknown look.")
    try:
        data = compositor.look_card(client, name)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return Response(data, media_type="image/png", headers={"Cache-Control": "max-age=3600"})


@app.get("/api/clients/{client}/fonts")
def client_fonts(client: str):
    """The client's own fonts and the ones saved for its titles. The app's library is known to the editor already."""
    try:
        pack = clients.load(client)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"own": [{"id": f"client:{r}", "name": n, "url": f"/api/clients/{client}/fonts/{r}"} for r, n in clients.ROLES.items()], "saved": pack.get("title_fonts") or {}}


@app.get("/api/clients/{client}/fonts/{role}")
def client_font(client: str, role: str):
    try:
        path = clients.font_file(clients.load(client), f"client:{role}")
    except ValueError:
        path = None
    if not path:
        raise HTTPException(status_code=404, detail="Font not found.")
    return FileResponse(path)


class SaveFont(BaseModel):
    slot: str
    font: str = ""


@app.post("/api/clients/{client}/fonts")
def save_client_font(client: str, req: SaveFont):
    """Uses a font for one kind of title in every coming video of this client."""
    try:
        return {"saved": clients.save_font(client, req.slot, req.font)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/clients/{client}/library")
def client_library(client: str):
    try:
        pack = clients.load(client)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return [{"file": k, "tags": v.get("tags", []), "layout": v.get("layout")} for k, v in clients.library(pack).items()]


@app.get("/api/clients/{client}/library/{name}")
def client_media(client: str, name: str):
    try:
        path = clients.media_path(clients.load(client), name)
    except ValueError:
        path = None
    if not path:
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(path)


@app.post("/api/clients/{client}/library")
def add_client_media(client: str, file: UploadFile = File(...), tags: str = Form(""), layout: str = Form("behind")):
    """Adds a photo or clip to the client's library; the same topic picks it up by itself next time."""
    data = file.file.read(120_000_001)
    if len(data) > 120_000_000:
        raise HTTPException(status_code=400, detail="That file is over 120 MB. Trim it to a few seconds first.")
    try:
        return {"file": clients.add_media(clients.load(client), file.filename, data, tags.split(","), layout)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


class StillRequest(BaseModel):
    job_id: str
    plan: list
    options: dict = {}
    t: float = 0.0


@app.post("/api/client-still")
def client_still(req: StillRequest):
    """One true frame of the client edit with an unsaved plan, plus the boxes of everything that can be moved in it."""
    try:
        jpeg, boxes = pipeline.client_still(req.job_id, req.plan, req.options, max(0.0, req.t))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"image": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode(), "boxes": boxes}


class LayersRequest(BaseModel):
    job_id: str
    plan: list
    options: dict = {}
    quick: bool = False
    fresh: bool = False


@app.post("/api/client-prepare")
def client_prepare(req: LayersRequest):
    """Readies live editing for a cut. Returns {"job"}; its result is {"url"} of the clean video."""
    return {"job": jobs.start(pipeline.client_prepare, req.job_id, req.plan, req.options, req.fresh)}


@app.post("/api/client-layers")
def client_layers(req: LayersRequest):
    """Everything the editor draws over the clean video, for an unsaved plan."""
    try:
        return pipeline.client_layers(req.job_id, req.plan, req.options, req.quick)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/client-sheet/{name}")
def client_sheet(name: str):
    from services import compositor
    data = compositor.sheet(name)
    if data is None:
        raise HTTPException(status_code=404, detail="This picture is no longer in memory.")
    return Response(data, media_type="image/jpeg" if name.endswith(".jpg") else "image/png", headers={"Cache-Control": "max-age=86400"})


class PeopleRequest(BaseModel):
    job_id: str
    ranges: list[list[int]]
    grade: bool = True


@app.post("/api/client-people")
def client_people(req: PeopleRequest):
    try:
        return pipeline.client_people(req.job_id, req.ranges, req.grade)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/clients/{client}/proxy/{name}")
def client_proxy(client: str, name: str):
    """A library file in a small form every browser can play."""
    from services import compositor
    try:
        path = compositor.proxy(clients.load(client), name, UPLOADS_DIR)
    except ValueError:
        path = None
    if not path:
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(path)


@app.get("/api/pictures/sources")
def picture_sources():
    return pictures.sources()


class PictureRequest(BaseModel):
    topic: str
    search: str = ""
    scene: str = ""
    meaning: str = ""
    source: str = "video"


@app.post("/api/clients/{client}/picture")
def find_picture(client: str, req: PictureRequest):
    """Real footage, a generated picture or a free photo for one moment. Returns {"job"}; its result is {"file", "source"}."""
    try:
        pack = clients.load(client)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    ready = pictures.sources()
    if req.source not in ready:
        raise HTTPException(status_code=400, detail="Unknown picture source.")
    if not ready[req.source]:
        need = {"video": "PIXABAY_API_KEY (free at pixabay.com/api/docs)", "generate": "CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN (free at dash.cloudflare.com)"}[req.source]
        raise HTTPException(status_code=400, detail=f"This needs a free key. Add {need} to the .env file.")
    topic = req.topic.strip()[:40] or "picture"
    scene = req.scene.strip()[:400] or topic

    def run(report):
        report({"video": "Looking through real footage", "generate": "Generating the picture", "photo": "Looking through free photos"}[req.source], 0.3)
        got = pictures.find(pack, topic, req.search.strip()[:80] or topic, scene, req.meaning.strip()[:200] or scene, (req.source,))
        if not got:
            raise ValueError("Nothing that really fits was found. Describe the picture differently, or add your own.")
        return got
    return {"job": jobs.start(run)}


# ───────────── pictures placed by hand, in a client's edit or an ordinary one ─────────────

def picture_pack(job_id: str, client: str):
    try:
        return inserts.pack_of(job_id, client)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/api/pictures/search")
def search_pictures(q: str, kind: str = "photos"):
    """Free photos or clips to choose from."""
    if kind not in ("photos", "videos"):
        raise HTTPException(status_code=400, detail="Unknown kind of picture.")
    if not pictures.sources()["video"]:
        raise HTTPException(status_code=400, detail="The free picture search needs PIXABAY_API_KEY (free at pixabay.com/api/docs) in the .env file.")
    return inserts.search(q, kind)


class IdeaRequest(BaseModel):
    text: str


@app.post("/api/pictures/idea")
def picture_idea(req: IdeaRequest):
    return {"search": inserts.idea(req.text)}


class TakeRequest(BaseModel):
    job_id: str
    client: str = ""
    link: str = ""
    kind: str = "photos"
    topic: str = ""
    credit: str = ""
    thumb: str = ""
    scene: str = ""


@app.post("/api/pictures/take")
def take_picture(req: TakeRequest):
    """Downloads one search result, or generates a picture of `scene`. Returns {"job"}; its result is {"file", "video", "ratio", "seconds"}."""
    pack, topic = picture_pack(req.job_id, req.client), req.topic.strip()[:40]
    if req.scene and not pictures.sources()["generate"]:
        raise HTTPException(status_code=400, detail="This needs a free Cloudflare key: CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN in the .env file.")

    def run(report):
        if req.scene:
            report("Generating the picture", 0.3)
            data = pictures.generate(req.scene.strip()[:400])
            if not data:
                raise ValueError("The picture could not be generated. Describe it differently, or try again in a minute.")
            return inserts.store(pack, (topic or "generated") + ".png", data, topic, "Generated picture")
        report("Downloading", 0.4)
        return inserts.fetch(pack, req.link, req.kind, topic, req.credit[:200], req.thumb)
    return {"job": jobs.start(run)}


@app.post("/api/pictures/upload")
def upload_picture(job_id: str = Form(...), client: str = Form(""), uploaded: str = Form(...), filename: str = Form(...), size: int = Form(0)):
    """A photo or clip from the editor's own device, as large as it likes: it was sent in pieces (/api/upload-part)."""
    path, pack = arrived(uploaded, size), picture_pack(job_id, client)
    try:
        return inserts.with_sound(job_id, pack, inserts.store_file(pack, os.path.basename(filename), path))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        if os.path.exists(path):
            os.remove(path)


@app.get("/api/pictures/{job_id}/list")
def list_pictures(job_id: str, client: str = ""):
    """Everything that was used before."""
    return [{"file": k, "tags": v.get("tags", [])} for k, v in clients.library(picture_pack(job_id, client)).items()]


@app.get("/api/pictures/{job_id}/facts/{name}")
def picture_facts(job_id: str, name: str, client: str = ""):
    try:
        pack = picture_pack(job_id, client)
        return inserts.with_sound(job_id, pack, inserts.facts(pack, name))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@app.get("/api/pictures/{job_id}/file/{name}")
def picture_file(job_id: str, name: str):
    """A picture of an ordinary project in a form every browser can show."""
    from services import compositor
    pack = picture_pack(job_id, "")
    path = inserts.playable(pack, name) or compositor.proxy(pack, name, UPLOADS_DIR, 3600)
    if not path:
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(path)


@app.post("/api/audio/upload")
def upload_audio(job_id: str = Form(...), uploaded: str = Form(...), filename: str = Form(...), size: int = Form(0)):
    """Music, a voice note or the sound of a video, for the timeline of any project. It was sent in pieces (/api/upload-part)."""
    path = arrived(uploaded, size)
    try:
        got = inserts.add_sound(job_id, os.path.basename(filename), path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    finally:
        if os.path.exists(path):
            os.remove(path)
    if not got:
        raise HTTPException(status_code=400, detail="No sound was found in this file. Try another one.")
    return got


class CaptionsForRequest(BaseModel):
    job_id: str
    sound: str
    start: float = 0.0
    seconds: float


@app.post("/api/captions-for")
def captions_for(req: CaptionsForRequest):
    """Captions for a clip or an audio file that was added on the timeline. Returns {"job"}; its result is {"captions"}, starting at 0."""
    return {"job": jobs.start(pipeline.captions_for, req.job_id, req.sound, req.start, req.seconds)}


class PremiereRequest(BaseModel):
    job_id: str
    name: str = ""


@app.post("/api/export-premiere")
def export_premiere(req: PremiereRequest):
    """The rough cut as Final Cut Pro 7 XML, cutting the original footage (Premiere Pro, DaVinci Resolve)."""
    try:
        xml = pipeline.premiere(req.job_id, req.name)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return Response(content=xml, media_type="application/xml",
                    headers={"Content-Disposition": 'attachment; filename="reelix_rough_cut.xml"'})


def uploaded_video(url: str) -> str:
    """Resolves a /uploads/... URL, refusing anything outside the uploads folder."""
    name = os.path.basename((url or "").split("?")[0])
    path = os.path.join(UPLOADS_DIR, name)
    if not name or not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Source video file not found.")
    return path


class RotoRequest(BaseModel):
    video_url: str
    captions: list


@app.post("/api/roto")
def build_roto(req: RotoRequest):
    """Person matte for the captions flagged `behind`, for the live preview."""
    video = uploaded_video(req.video_url)

    def run(report):
        report("Loading the roto model", 0.0)
        out = roto.matte_for(video, req.captions, UPLOADS_DIR, lambda f: report("Cutting out the person", f))
        return {"matte_url": f"/uploads/{os.path.basename(out['path'])}", "suggest_y": out["suggest_y"],
                "person_found": out["person_found"]}
    return {"job": jobs.start(run)}


class ExportSrtRequest(BaseModel):
    captions: list


@app.post("/api/export-srt")
def export_srt(req: ExportSrtRequest):
    """
    Generates and returns standard .srt file download.
    """
    srt_text = generate_srt_content(req.captions)
    return Response(
        content=srt_text,
        media_type="application/x-subrip",
        headers={"Content-Disposition": 'attachment; filename="sublyx_captions.srt"'},
    )


class ExportVideoRequest(BaseModel):
    video_url: str
    captions: list
    style: dict
    resolution: str = "original"
    sound: list = []
    job_id: str = ""
    pictures: list = []
    audio: list = []


@app.post("/api/export-video")
def export_video(req: ExportVideoRequest):
    """Starts the final render. Returns {"job"}; its result is {"export_url", "resolution"}."""
    video = uploaded_video(req.video_url)
    try:
        placed = inserts.usable(req.pictures, inserts.pack_of(req.job_id), get_video_info(video)["duration"]) if req.pictures else []
        added = inserts.tracks(req.job_id, req.audio, get_video_info(video)["duration"]) if req.audio else []
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))

    def run(report):
        path = render_captioned_video(
            video_path=video, captions=req.captions, style_config=req.style, output_dir=EXPORTS_DIR,
            resolution=req.resolution or "original", matte_dir=UPLOADS_DIR, progress=report, placed=placed,
        )
        if req.sound or added:
            report("Mixing the sound", 0.98)
            inserts.mix(path, req.sound, added)
        return {"export_url": f"/exports/{os.path.basename(path)}", "resolution": req.resolution or "original"}
    return {"job": jobs.start(run)}


# Supabase Integration Endpoints
from services.supabase_client import (
    get_supabase_health,
    save_project_to_supabase,
    get_project_from_supabase,
    is_supabase_configured
)

@app.get("/api/supabase/status")
def supabase_status():
    return get_supabase_health()

class SupabaseSaveRequest(BaseModel):
    project_id: str
    project_data: dict

@app.post("/api/supabase/save-project")
def supabase_save(req: SupabaseSaveRequest):
    if not is_supabase_configured():
        return {"saved": False, "message": "Supabase is not configured yet. Add SUPABASE_URL and SUPABASE_ANON_KEY to .env."}
    
    res = save_project_to_supabase(req.project_id, req.project_data)
    if res:
        return {"saved": True, "data": res}
    return {"saved": False, "message": "Failed to save project to Supabase."}

@app.get("/api/supabase/get-project/{project_id}")
def supabase_get(project_id: str):
    if not is_supabase_configured():
        raise HTTPException(status_code=400, detail="Supabase is not configured.")
    data = get_project_from_supabase(project_id)
    if not data:
        raise HTTPException(status_code=404, detail="Project not found on Supabase.")
    return data
