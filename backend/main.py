"""
REELIX — FastAPI Backend
AI Video Captioning, Translation & Studio Editor API
"""

import json
import os
import shutil
import re
import uuid
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

# Ensure FFmpeg / FFprobe in venv/bin is in PATH
venv_bin = os.path.join(os.path.dirname(__file__), "venv", "bin")
if os.path.exists(venv_bin) and venv_bin not in os.environ.get("PATH", ""):
    os.environ["PATH"] = f"{venv_bin}:{os.environ.get('PATH', '')}"

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from services import jobs, roughcut
from services.audio import extract_audio, get_video_info
from services.captions import build_captions
from services.export import export_overlay, export_video, premiere_package
from services.jobs import UserError
from services.llm import LLMUnavailable, complete_json, get_gemini_api_key
from services.srt import generate_srt_content
from services.stt import TranscriptionError, transcribe
from services.timeline import edited_captions

app = FastAPI(title="REELIX API", version="2.0.0")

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
app.mount("/exports", StaticFiles(directory=EXPORTS_DIR), name="exports")


@app.get("/")
def root():
    return {
        "status": "online",
        "service": "REELIX Studio Backend API",
        "docs": "/docs",
        "frontend": "http://localhost:5173",
    }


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
        "has_gemini_key": bool(get_gemini_api_key()),
        "dns_groq_ok": dns_ok,
        "dns_error": dns_err,
        "groq_api_ok": groq_ok,
        "groq_api_error": groq_err,
    }


# ─────────────────────────── Processing ───────────────────────────

VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi"}


def _analysis_path(project_id: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{8}", project_id or ""):
        raise HTTPException(status_code=404, detail="Project not found.")
    return os.path.join(TEMP_DIR, f"analysis_{project_id}.json")


def _load_analysis(project_id: str) -> dict:
    path = _analysis_path(project_id)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="The analysis for this video is no longer on the server. Upload the video again.")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _source_video(video_url: str) -> str:
    """Absolute path of an uploaded video; refuses anything outside the uploads folder."""
    path = os.path.join(UPLOADS_DIR, os.path.basename((video_url or "").replace("\\", "/")))
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="The source video is no longer on the server. Upload it again to export.")
    return path


def _cuts_for(analysis: dict, wav_path: str, options: dict) -> list:
    samples, rate = roughcut.load_wav(wav_path)
    return roughcut.build_cuts(roughcut.loudness(samples, rate), analysis["words"], analysis["duration"],
                               analysis["fps"], analysis["mistakes"], options)


def _process(video_path, filename, project_id, spoken, target, engine, vocabulary, options, progress) -> dict:
    progress(5, "Extracting audio")
    info = get_video_info(video_path)
    if not info.get("has_audio"):
        raise UserError("This video has no audio track, so there is nothing to caption.")
    wav = extract_audio(video_path, os.path.join(TEMP_DIR, f"audio_{project_id}.wav"))
    samples, rate = roughcut.load_wav(wav)
    db = roughcut.loudness(samples, rate)
    duration = info["duration"] or len(samples) / rate

    progress(15, "Transcribing every word")
    try:
        speech = transcribe(wav, spoken, vocabulary, engine)
    except TranscriptionError as exc:
        raise UserError(str(exc)) from exc
    words, notices = speech["words"], list(speech["notices"])
    if not words:
        raise UserError("No speech was found in this video.")

    progress(55, "Finding stammers and retakes")
    mistakes = roughcut.find_mistakes(words)
    try:
        mistakes += roughcut.llm_mistakes(words, complete_json)
    except LLMUnavailable:
        notices.append("Reworded retakes were not checked because no AI text model answered. Exact repeats and stammers were.")

    analysis = {"words": words, "mistakes": mistakes, "duration": duration, "fps": info["fps"],
                "engine": speech["engine"], "language": speech["language"]}
    with open(_analysis_path(project_id), "w", encoding="utf-8") as fh:
        json.dump(analysis, fh, ensure_ascii=False)
    cuts = roughcut.build_cuts(db, words, duration, info["fps"], mistakes, options)

    progress(70, f"Writing {target} captions")
    try:
        captions, more = build_captions(words, cuts, target)
    except LLMUnavailable as exc:
        raise UserError(f"The transcript is ready but {target} translation failed: {exc}") from exc

    return {
        "id": project_id, "job_id": project_id, "video_url": f"/uploads/{os.path.basename(video_path)}",
        "filename": filename, "duration": duration, "resolution": f"{info['width']}x{info['height']}",
        "fps": info["fps"], "source_language": speech["language"] or spoken, "target_language": target,
        "engine": speech["engine"], "notices": notices + more, "captions": captions, "cuts": cuts,
        "waveform": roughcut.waveform(db),
    }


@app.post("/api/process-video")
def process_video(
    file: UploadFile = File(...),
    spoken_language: str = Form("Tanglish"),
    target_language: str = Form("Tanglish"),
    engine: str = Form("auto"),
    vocabulary: str = Form(""),
    cut_options: str = Form("{}"),
):
    """Saves the upload and starts analysis. Poll /api/jobs/{job} for progress and the result."""
    if not (get_gemini_api_key() or get_groq_api_key()):
        raise HTTPException(status_code=500, detail="No AI key configured. Add GEMINI_API_KEY and/or GROQ_API_KEY to your .env file.")
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in VIDEO_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type. Use {', '.join(sorted(VIDEO_EXTENSIONS))}.")
    try:
        options = json.loads(cut_options or "{}")
    except json.JSONDecodeError:
        options = {}

    project_id = uuid.uuid4().hex[:8]
    path = os.path.join(UPLOADS_DIR, f"video_{project_id}{ext}")
    with open(path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    words = [v for v in re.split(r"[,\n]", vocabulary) if v.strip()]
    return {"job": jobs.start(lambda progress: _process(
        path, file.filename, project_id, spoken_language, target_language, engine, words, options, progress))}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="This job is gone, usually because the server restarted. Please try again.")
    return job


class RecutRequest(BaseModel):
    options: dict = {}


@app.post("/api/projects/{project_id}/recut")
def recut(project_id: str, req: RecutRequest):
    """Rebuilds the cut list with new settings. Uses the saved transcript, so it costs no API quota."""
    analysis = _load_analysis(project_id)
    wav = os.path.join(TEMP_DIR, f"audio_{project_id}.wav")
    if not os.path.exists(wav):
        raise HTTPException(status_code=404, detail="The audio for this video is no longer on the server. Upload the video again.")
    return {"cuts": _cuts_for(analysis, wav, req.options)}


class LanguageRequest(BaseModel):
    target_language: str
    cuts: list = []


@app.post("/api/projects/{project_id}/captions")
def recaption(project_id: str, req: LanguageRequest):
    """Captions in another language from the saved transcript, without transcribing again."""
    try:
        captions, notices = build_captions(_load_analysis(project_id)["words"], req.cuts, req.target_language)
    except LLMUnavailable as exc:
        raise HTTPException(status_code=502, detail=f"Translation failed: {exc}")
    return {"captions": captions, "notices": notices}


# ─────────────────────────── Export ───────────────────────────

class ExportSrtRequest(BaseModel):
    captions: list
    cuts: list = []
    duration: float = 0
    fps: float = 30


@app.post("/api/export-srt")
def export_srt(req: ExportSrtRequest):
    """SRT timed to the rough cut (or to the original video when nothing is cut)."""
    captions = edited_captions(req.captions, req.cuts, req.duration, req.fps) if req.duration else req.captions
    return Response(
        content=generate_srt_content(captions),
        media_type="application/x-subrip",
        headers={"Content-Disposition": 'attachment; filename="reelix_captions.srt"'},
    )


class ExportVideoRequest(BaseModel):
    video_url: str
    captions: list
    style: dict
    cuts: list = []
    resolution: str = "original"


@app.post("/api/export-video")
def start_export_video(req: ExportVideoRequest):
    path = _source_video(req.video_url)

    def work(progress):
        out = export_video(path, req.captions, req.style, req.cuts, req.resolution or "original", EXPORTS_DIR, progress)
        return {"export_url": f"/exports/{os.path.basename(out)}", "resolution": req.resolution or "original"}
    return {"job": jobs.start(work)}


@app.post("/api/export-overlay")
def start_export_overlay(req: ExportVideoRequest):
    path = _source_video(req.video_url)

    def work(progress):
        out = export_overlay(path, req.captions, req.style, req.cuts, EXPORTS_DIR, progress)
        return {"export_url": f"/exports/{os.path.basename(out)}", "resolution": "overlay"}
    return {"job": jobs.start(work)}


class PremiereRequest(BaseModel):
    video_url: str
    filename: str = "video.mp4"
    name: str = "REELIX rough cut"
    captions: list
    cuts: list = []


@app.post("/api/export-premiere")
def export_premiere(req: PremiereRequest):
    """ZIP with an editable cut sequence for Premiere Pro / DaVinci Resolve and matching captions."""
    data = premiere_package(_source_video(req.video_url), os.path.basename(req.filename), req.name, req.captions, req.cuts)
    return Response(content=data, media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="reelix_premiere.zip"'})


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
