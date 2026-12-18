"""Local-only API. A random Electron-issued token protects mutating routes."""
import asyncio
import os
import uuid
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from database import init, connection
from episode_detector import scan
from pipeline import probe, process_job, VOICES
from config import PROJECTS

app = FastAPI(title="Social Movie Pro", version="0.1.0")
TOKEN = os.environ.get("SMP_LOCAL_TOKEN")
if not TOKEN:
    raise RuntimeError("SMP_LOCAL_TOKEN is required")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "app://."], allow_methods=["*"], allow_headers=["*"])
active = set()
subscribers = set()
queue_state = {"paused": False, "worker": None}


class ImportRequest(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    folder: str
    output_folder: str | None = None

class SegmentPatch(BaseModel):
    id: str
    khmer: str | None = None
    speaker: str | None = None
    voice: str | None = None
    approved: bool | None = None

def auth(authorization):
    if authorization != f"Bearer {TOKEN}": raise HTTPException(401, "Invalid local authorization")

def announce(job_id, stage, progress):
    with connection() as db:
        db.execute("UPDATE jobs SET stage=?, progress=?, status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (stage, progress, "completed" if stage == "completed" else "running", job_id))
    for q in list(subscribers):
        try: q.put_nowait({"job_id": job_id, "stage": stage, "progress": progress})
        except asyncio.QueueFull: pass

@app.on_event("startup")
def startup():
    init()

@app.get("/health")
def health():
    return {"status": "ok", "service": "social-movie-pro", "version": "0.1.0"}

@app.get("/media/preview/{job_id}")
def media_preview(job_id: str, token: str):
    auth(f"Bearer {token}")
    with connection() as db:
        row = db.execute("SELECT source_path FROM jobs WHERE id=?", (job_id,)).fetchone()
    if row is None: raise HTTPException(404, "Episode not found")
    path = Path(row["source_path"])
    if not path.is_file(): raise HTTPException(404, "Source video missing")
    return FileResponse(path, media_type="video/mp4")

@app.get("/voices")
def voices(authorization: str | None = Header(None)):
    auth(authorization)
    return VOICES

@app.get("/projects")
def projects(authorization: str | None = Header(None)):
    auth(authorization)
    with connection() as db:
        return [dict(row) for row in db.execute("SELECT * FROM projects ORDER BY created_at DESC")]

@app.post("/batch/import")
def batch_import(req: ImportRequest, authorization: str | None = Header(None)):
    auth(authorization)
    items = scan(req.folder)
    if not items: raise HTTPException(400, "No supported video files found")
    pid = str(uuid.uuid4())
    target = Path(req.output_folder).expanduser().resolve() if req.output_folder else PROJECTS / pid
    target.mkdir(parents=True, exist_ok=True)
    with connection() as db:
        db.execute("INSERT INTO projects (id,name,source_dir,output_dir) VALUES (?,?,?,?)", (pid, req.name, str(Path(req.folder).resolve()), str(target)))
        for item in items:
            jid = str(uuid.uuid4())
            destination = target / f"{Path(item['name']).stem}_KH.mp4"
            db.execute("INSERT INTO jobs (id,project_id,episode,source_path,output_path) VALUES (?,?,?,?,?)", (jid, pid, item["episode"], item["path"], str(destination)))
    return {"project_id": pid, "count": len(items), "episodes": items}

@app.get("/batch/jobs")
def jobs(project_id: str | None = None, authorization: str | None = Header(None)):
    auth(authorization)
    with connection() as db:
        if project_id:
            rows = db.execute("SELECT * FROM jobs WHERE project_id=? ORDER BY episode, created_at", (project_id,))
        else:
            rows = db.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 2000")
        return [dict(row) for row in rows]

@app.get("/subtitles/{job_id}")
def subtitles(job_id: str, authorization: str | None = Header(None)):
    auth(authorization)
    with connection() as db:
        return [dict(x) for x in db.execute("SELECT * FROM segments WHERE job_id=? ORDER BY start", (job_id,))]

@app.patch("/subtitles/{job_id}")
def update_subtitles(job_id: str, changes: list[SegmentPatch], authorization: str | None = Header(None)):
    auth(authorization)
    with connection() as db:
        for item in changes:
            fields = item.model_dump(exclude_none=True, exclude={"id"})
            if not fields: continue
            if "voice" in fields and fields["voice"] not in VOICES: raise HTTPException(400, "Unknown voice")
            if "approved" in fields: fields["approved"] = int(fields["approved"])
            sql = ", ".join(f"{key}=?" for key in fields)
            db.execute(f"UPDATE segments SET {sql} WHERE id=? AND job_id=?", (*fields.values(), item.id, job_id))
    return {"updated": len(changes)}

async def execute(jid):
    try:
        with connection() as db:
            row = db.execute("SELECT j.*, p.output_dir FROM jobs j JOIN projects p ON p.id=j.project_id WHERE j.id=?", (jid,)).fetchone()
            if not row: return
            job = dict(row)
            segments = [dict(x) for x in db.execute("SELECT * FROM segments WHERE job_id=? ORDER BY start", (jid,))]
        result = await process_job(job, segments, lambda stage, progress: announce(jid, stage, progress))
        if result.get("review_required"):
            with connection() as db:
                for s in result["segments"]:
                    db.execute("INSERT INTO segments (id,job_id,start,end,chinese,khmer) VALUES (?,?,?,?,?,?)", (str(uuid.uuid4()), jid, s["start"], s["end"], s["chinese"], s["khmer"]))
                db.execute("UPDATE jobs SET status='awaiting_review',stage='awaiting_review',progress=0.5 WHERE id=?", (jid,))
        else:
            with connection() as db: db.execute("UPDATE jobs SET status='completed' WHERE id=?", (jid,))
    except asyncio.CancelledError:
        with connection() as db: db.execute("UPDATE jobs SET status='interrupted', stage='interrupted' WHERE id=?", (jid,))
        raise
    except Exception as exc:
        with connection() as db: db.execute("UPDATE jobs SET status='failed', error=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (str(exc)[:1500], jid))
    finally:
        active.discard(jid)


@app.get("/batch/status")
def batch_status(authorization: str | None = Header(None)):
    auth(authorization)
    running = queue_state["worker"] is not None and not queue_state["worker"].done()
    return {"running": running, "paused": queue_state["paused"], "active_jobs": list(active)}

async def queue_loop():
    try:
        while not queue_state["paused"]:
            with connection() as db:
                row = db.execute(
                    """SELECT j.id FROM jobs j
                       WHERE j.status IN ('pending','interrupted')
                       ORDER BY j.created_at, j.episode LIMIT 1"""
                ).fetchone()
            if row is None:
                break
            job_id = row["id"]
            with connection() as db:
                db.execute("UPDATE jobs SET status='running', error=NULL WHERE id=?", (job_id,))
            active.add(job_id)
            await execute(job_id)
    finally:
        queue_state["worker"] = None

@app.post("/batch/start")
async def start_queue(authorization: str | None = Header(None)):
    auth(authorization)
    if active:
        raise HTTPException(409, "An episode is already processing")
    if queue_state["worker"] is not None and not queue_state["worker"].done():
        raise HTTPException(409, "Batch queue already running")
    queue_state["paused"] = False
    queue_state["worker"] = asyncio.create_task(queue_loop())
    return {"status": "started"}

@app.post("/batch/pause")
def pause_queue(authorization: str | None = Header(None)):
    auth(authorization)
    queue_state["paused"] = True
    return {"status": "pausing_after_current_episode"}

@app.post("/batch/resume")
async def resume_queue(authorization: str | None = Header(None)):
    return await start_queue(authorization)

@app.post("/batch/start/{job_id}")
async def start_job(job_id: str, authorization: str | None = Header(None)):
    auth(authorization)
    if active: raise HTTPException(409, "Another AI job is already active")
    with connection() as db:
        row = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row: raise HTTPException(404, "Job not found")
        if row["status"] == "completed": raise HTTPException(409, "Already completed")
        db.execute("UPDATE jobs SET status='running',error=NULL WHERE id=?", (job_id,))
    active.add(job_id)
    asyncio.create_task(execute(job_id))
    return {"job_id": job_id, "status": "running"}

@app.post("/batch/retry/{job_id}")
async def retry(job_id: str, authorization: str | None = Header(None)):
    return await start_job(job_id, authorization)

@app.websocket("/ws/progress")
async def progress_ws(ws: WebSocket):
    if ws.query_params.get("token") != TOKEN:
        await ws.close(code=1008)
        return
    await ws.accept()
    q = asyncio.Queue(maxsize=100)
    subscribers.add(q)
    try:
        while True: await ws.send_json(await q.get())
    finally: subscribers.discard(q)
