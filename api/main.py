"""Local Reverse Foley API. Each queued film has an unguessable, private job URL."""
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from renderer.production import produce

ROOT = Path(__file__).resolve().parents[1]
JOBS = ROOT / ".runtime" / "jobs"
JOBS.mkdir(parents=True, exist_ok=True)
EXECUTOR = ThreadPoolExecutor(max_workers=1)
LOCK = threading.Lock()
LIMITS = {"short":3, "medium":5, "long":7}

def put(folder, **changes):
    with LOCK:
        path = folder / "status.json"
        data = json.loads(path.read_text(encoding="utf8")) if path.exists() else {}
        data.update(changes)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
        tmp.replace(path)

def status(folder):
    with LOCK:
        return json.loads((folder / "status.json").read_text(encoding="utf8"))

def run(folder):
    try:
        brief = json.loads((folder / "brief.json").read_text(encoding="utf8"))
        produce(folder, brief, lambda **fields: put(folder, **fields))
        put(folder, state="ready", progress=100, step="Ready to screen")
    except Exception as exc:
        logging.exception("Film production failed for %s", folder.name)
        put(folder, state="failed", step="Render interrupted", error=str(exc)[:320])

@asynccontextmanager
async def lifespan(app):
    for folder in sorted(JOBS.iterdir(), key=lambda p:p.stat().st_mtime):
        if (folder/"status.json").exists() and status(folder).get("state") in ("queued","working"):
            EXECUTOR.submit(run, folder)
    yield

app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)

@app.get("/api/health")
def health():
    return {"status":"online"}

@app.post("/api/films", status_code=202)
async def create(takes:list[UploadFile], format:str=Form(), genre:str=Form()):
    if format not in LIMITS or not 1 <= len(takes) <= LIMITS[format]:
        raise HTTPException(422, "Choose a valid format and record at least one take.")
    if not genre.strip() or len(genre)>64:
        raise HTTPException(422, "Choose a genre of up to 64 characters.")
    if sum(1 for p in JOBS.glob("*/status.json") if status(p.parent)["state"] in ("working","queued")) >= 8:
        raise HTTPException(429, "The render queue is full. Please try again later.")
    token = secrets.token_urlsafe(20)
    folder = JOBS / token
    folder.mkdir()
    try:
        for i,take in enumerate(takes):
            # The studio sends mono, 16-bit PCM. Verify before accepting a job.
            import io, wave
            data = await take.read(3_000_001)
            if len(data)>3_000_000:
                raise HTTPException(413,"Recording too long.")
            try:
                with wave.open(io.BytesIO(data)) as wav:
                    if wav.getsampwidth()!=2 or wav.getnchannels()!=1 or not 8000<=wav.getframerate()<=48000 or not .12<=wav.getnframes()/wav.getframerate()<=30.2:
                        raise ValueError()
                    if len(wav.readframes(wav.getnframes()))!=wav.getnframes()*2:
                        raise ValueError()
            except (ValueError, EOFError, wave.Error):
                raise HTTPException(422,"One recording could not be read. Please record it again.")
            (folder/f"take-{i}.wav").write_bytes(data)
        (folder/"brief.json").write_text(json.dumps({"format":format,"genre":genre.strip(),"count":len(takes)}),encoding="utf8")
        put(folder,id=token,state="queued",step="In the render queue",progress=0,created=time.time())
    except Exception:
        shutil.rmtree(folder)
        raise
    EXECUTOR.submit(run, folder)
    return {"id":token}

def locate(token):
    if not re.fullmatch(r"[A-Za-z0-9_-]{27}",token) or not (JOBS/token/"status.json").is_file():
        raise HTTPException(404,"Film not found.")
    return JOBS/token

@app.get("/api/films/{token}")
def get_film(token:str):
    return status(locate(token))

@app.get("/api/films/{token}/movie")
def movie(token:str, download:bool=False):
    folder=locate(token)
    if status(folder)["state"]!="ready":
        raise HTTPException(409,"Film is still in production.")
    return FileResponse(folder/"film.mp4",media_type="video/mp4",filename="reverse-foley.mp4" if download else None)

@app.get("/api/films/{token}/preview")
def preview(token:str):
    folder=locate(token)
    picture=folder/"preview.jpg"
    return FileResponse(picture if picture.is_file() else ROOT/"studio/public/poster.webp",headers={"Cache-Control":"no-store"})

if (ROOT/"studio/dist").is_dir():
    app.mount("/",StaticFiles(directory=ROOT/"studio/dist",html=True), name="studio")

