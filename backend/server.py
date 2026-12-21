"""Local-only API. A random Electron-issued token protects mutating routes."""
import asyncio
import os
import uuid
import secrets
import mimetypes
import json
from voice_engines import PROFILES, runtime_status, VoiceSession, preflight
from subtitles import parse_srt, export_srt
from dialogue_quality import translation_problem, translation_warning, is_translation_warning
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from database import init, connection
from episode_detector import scan, episode_number, natural_key
from pipeline import probe, process_job, VOICES, speak
from config import PROJECTS, ROOT
from audio_sync import waveform
from typing import Literal
from model_manager import CATALOG, list_models, install_many, reserve, busy as models_busy, installed

app = FastAPI(title="Social Movie Pro", version="0.3.18")
TOKEN = os.environ.get("SMP_LOCAL_TOKEN")
if not TOKEN:
    raise RuntimeError("SMP_LOCAL_TOKEN is required")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "app://.", "null"], allow_methods=["*"], allow_headers=["*"])
active = set()
subscribers = set()
queue_state = {"paused": False, "worker": None}
cancel_requested=set()
class JobCancelled(Exception): pass



class ImportRequest(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    folder: str | None = None
    files: list[str] = Field(default_factory=list, max_length=2000)
    mode: str = "review"
    consent: bool = False
    output_folder: str | None = None

class SegmentPatch(BaseModel):
    id: str
    khmer: str | None = None
    speaker: str | None = None
    voice: str | None = None
    approved: bool | None = None
    start: float | None = Field(default=None, ge=0)
    end: float | None = Field(default=None, gt=0)

def auth(authorization):
    if not secrets.compare_digest(authorization or "", f"Bearer {TOKEN}"): raise HTTPException(401, "Invalid local authorization")

def announce(job_id, stage, progress):
    with connection() as db:
        db.execute("UPDATE jobs SET stage=?, progress=?, status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (stage, progress, "completed" if stage == "completed" else "running", job_id))
    for q in list(subscribers):
        try: q.put_nowait({"job_id": job_id, "stage": stage, "progress": progress})
        except asyncio.QueueFull: pass

@app.on_event("startup")
def startup():
    init()
    # Repair legacy stale translation warnings after upgrading without changing timing flags.
    with connection() as db:
        for job in db.execute("SELECT DISTINCT j.id FROM jobs j JOIN segments s ON s.job_id=j.id WHERE j.status NOT IN ('running','completed','cancelled') AND (s.timing_warning IS NOT NULL OR j.stage='timing_review')").fetchall():
            reconcile_review(db, job["id"])

@app.get("/health")
def health():
    return {"status": "ok", "service": "social-movie-pro", "version": "0.3.18"}

@app.get("/media/preview/{job_id}")
def media_preview(job_id: str, token: str, kind: Literal["source", "rendered"]="source"):
    auth(f"Bearer {token}")
    with connection() as db:
        row = db.execute("SELECT source_path, output_path, status FROM jobs WHERE id=?", (job_id,)).fetchone()
    if row is None: raise HTTPException(404, "Episode not found")
    if kind == "rendered":
        if row["status"] != "completed" or not row["output_path"]:
            raise HTTPException(409, "Dubbed output is not ready")
        path = Path(row["output_path"])
        if path.resolve() == Path(row["source_path"]).resolve():
            raise HTTPException(409, "Output points to original source")
    else:
        path = Path(row["source_path"])
    if not path.is_file(): raise HTTPException(404, "Dubbed output missing" if kind == "rendered" else "Source video missing")
    return FileResponse(path, media_type=mimetypes.guess_type(path)[0] or "application/octet-stream", headers={"Cache-Control":"no-store"})

@app.get("/jobs/{job_id}/waveform")
def job_waveform(job_id: str, authorization: str | None=Header(None)):
    auth(authorization)
    with connection() as db:
        row=db.execute("SELECT source_path FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row: raise HTTPException(404,"Episode not found")
    try: return waveform(row["source_path"])
    except (ValueError,OSError): raise HTTPException(422,"Could not decode source audio")

class LogoPreview(BaseModel):
    path: str

@app.post("/jobs/{job_id}/logo-preview")
def logo_preview(job_id: str, payload: LogoPreview, authorization: str | None=Header(None)):
    auth(authorization)
    import base64
    with connection() as db:
        if not db.execute("SELECT 1 FROM jobs WHERE id=?",(job_id,)).fetchone(): raise HTTPException(404,"Episode not found")
    path=Path(payload.path)
    formats={".png":"image/png",".jpg":"image/jpeg",".jpeg":"image/jpeg",".webp":"image/webp"}
    if path.suffix.lower() not in formats or not path.is_file() or path.stat().st_size>8*1024*1024: raise HTTPException(400,"Logo must be a PNG, JPEG or WebP image under 8 MB")
    content=path.read_bytes()
    return {"image":"data:"+formats[path.suffix.lower()]+";base64,"+base64.b64encode(content).decode("ascii")}

def ai_defaults():
    with connection() as db:
        row=db.execute("SELECT value FROM preferences WHERE key='ai_settings'").fetchone()
    if row:
        try: return AISettings.model_validate_json(row["value"]).model_dump()
        except ValueError: pass
    return AISettings().model_dump()

class AISettings(BaseModel):
    auto_timing: bool = True
    profile: Literal["standard","lite","balanced","professional"]="standard"
    whisper_size: Literal["small","medium"]="medium"
    device: Literal["auto","cpu"]="auto"
    tts_engine: Literal["edge","gguf","voxcpm"]="edge"

@app.patch("/ai/settings")
async def save_ai_settings(payload: AISettings, project_id: str | None=None, authorization: str | None=Header(None)):
    auth(authorization)
    if active or queue_state["worker"] is not None or models_busy(): raise HTTPException(409,"Wait for active processing")
    data=payload.model_dump()
    with connection() as db:
        if project_id and not db.execute("SELECT 1 FROM projects WHERE id=?",(project_id,)).fetchone():
            raise HTTPException(404,"Project not found")
        db.execute("INSERT INTO preferences(key,value) VALUES ('ai_settings',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(json.dumps(data),))
        updated=0
        if project_id:
            updated=db.execute("UPDATE jobs SET tts_engine=?,whisper_size=?,device=?,auto_timing=? WHERE project_id=? AND status NOT IN ('running','completed','cancelled')",
                (data["tts_engine"],data["whisper_size"],data["device"],int(data["auto_timing"]),project_id)).rowcount
    return {"settings":data,"updated":updated}

class Permissions(BaseModel):
    accepted: bool

@app.get("/preferences/permissions")
def get_permissions(authorization: str | None=Header(None)):
    auth(authorization)
    with connection() as db:
        row=db.execute("SELECT value FROM preferences WHERE key='media_ai_permissions_v1'").fetchone()
    return {"accepted": row["value"]=="true" if row else None}

@app.put("/preferences/permissions")
def save_permissions(payload: Permissions, authorization: str | None=Header(None)):
    auth(authorization)
    with connection() as db:
        db.execute("INSERT INTO preferences(key,value) VALUES ('media_ai_permissions_v1',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                   ("true" if payload.accepted else "false",))
    return {"accepted":payload.accepted}

class DeliveryStyle(BaseModel):
    voice_style: Literal["conversational","strong","weak","news","storytelling","movie","announcement","broadcaster","calm","excited","serious","sad"]

@app.patch("/jobs/{job_id}/voice-style")
def set_voice_style(job_id: str, payload: DeliveryStyle, authorization: str | None=Header(None)):
    auth(authorization)
    if active or queue_state["worker"] is not None: raise HTTPException(409,"Wait for active processing")
    with connection() as db:
        updated=db.execute("UPDATE jobs SET voice_style=? WHERE id=? AND status NOT IN ('running','completed','cancelled')",(payload.voice_style,job_id))
        if not updated.rowcount: raise HTTPException(409,"Select an editable episode or create a new take")
    return payload.model_dump()

@app.get("/system")
def system_info(authorization: str | None=Header(None)):
    auth(authorization)
    import platform, shutil
    from pipeline import stage_devices
    memory={}
    try:
        import psutil
        ram=psutil.virtual_memory()
        memory={"ram_bytes":ram.total,"ram_available_bytes":ram.available,"cpu_percent":psutil.cpu_percent(),
                "recommended_profile":"lite" if ram.total < 12*2**30 else "standard"}
    except ImportError: pass
    return {**memory,"ai_settings":ai_defaults(),"voice_runtimes":runtime_status(),
            "platform":platform.system(),"architecture":platform.machine(),
            "cpu_threads":os.cpu_count(),"free_disk_bytes":shutil.disk_usage(ROOT).free,
            "stage_devices":dict(stage_devices)}

@app.get("/models")
def models(authorization: str | None=Header(None)):
    auth(authorization)
    return list_models()

@app.post("/models/{key}/download")
async def download_model(key: str, consent: bool=False, authorization: str | None=Header(None)):
    auth(authorization)
    if not consent or key not in CATALOG: raise HTTPException(400,"Valid model and explicit consent required")
    if active or queue_state["worker"] is not None or models_busy(): raise HTTPException(409,"Wait for the current AI operation")
    reserve([key])
    asyncio.create_task(install_many([key]))
    return {"status":"queued"}

@app.post("/models/download-all")
async def download_all(consent: bool=False, authorization: str | None=Header(None)):
    auth(authorization)
    if not consent: raise HTTPException(400,"Explicit consent required")
    if active or queue_state["worker"] is not None or models_busy(): raise HTTPException(409,"Wait for the current AI operation")
    settings=ai_defaults()
    wanted=["whisper_small" if settings["whisper_size"]=="small" else "whisper","translation","separation"]
    if settings["tts_engine"]!="edge": wanted.append(settings["tts_engine"])
    keys=[k for k in wanted if not installed(k)]
    reserve(keys)
    asyncio.create_task(install_many(keys))
    return {"queued":keys}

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
    if req.mode not in {"review","auto"}: raise HTTPException(400,"Invalid processing mode")
    try:
        items = scan(req.folder) if req.folder else [
            {"path":str(Path(v).resolve()),"name":Path(v).name,"episode":episode_number(Path(v).stem)} for v in req.files
        ]
    except ValueError as exc: raise HTTPException(400,str(exc))
    if not items: raise HTTPException(400, "No supported video files found. Choose a folder containing MP4, MOV, MKV, AVI, WEBM or M4V files.")
    items.sort(key=lambda item:(item["episode"] is None,item["episode"] or 0,natural_key(item["name"]),natural_key(item["path"])))
    pid = str(uuid.uuid4())
    target = Path(req.output_folder).expanduser().resolve() if req.output_folder else PROJECTS / pid
    target = target / ("SMP_" + pid[:8])
    try: target.mkdir(parents=True, exist_ok=False)
    except OSError as exc: raise HTTPException(400,"Cannot create output folder: "+str(exc))
    warnings=[]
    seen=set()
    valid=[]
    for item in items:
        path=Path(item["path"])
        if path in seen: continue
        seen.add(path)
        try:
            if not path.is_file() or path.suffix.lower() not in {".mp4",".mov",".mkv",".avi",".webm",".m4v"}: raise ValueError("Unsupported file")
            streams=probe(path).get("streams",[])
            if not {"video","audio"} <= {x.get("codec_type") for x in streams}: raise ValueError("Missing video or audio")
            valid.append(item)
        except Exception as exc: warnings.append(f"{path.name}: invalid media ({type(exc).__name__})")
    if not valid:
        target.rmdir()
        raise HTTPException(400,"No valid video/audio files")
    counts={}
    for item in valid:
        ep=item["episode"]
        if ep is not None: counts[ep]=counts.get(ep,0)+1
    warnings += [f"Duplicate episode {ep}" for ep,n in counts.items() if n>1]
    job_ids=[]
    settings=ai_defaults()
    with connection() as db:
        db.execute("INSERT INTO projects (id,name,source_dir,output_dir) VALUES (?,?,?,?)", (pid, req.name, str(Path(req.folder).resolve()) if req.folder else "", str(target)))
        for i,item in enumerate(valid):
            jid = str(uuid.uuid4())
            job_ids.append(jid)
            destination = target / f"{i+1:04d}_{Path(item['name']).stem}_KH.mp4"
            db.execute("INSERT INTO jobs (id,project_id,episode,source_path,output_path,mode,consent,tts_engine,whisper_size,device,auto_timing) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (jid,pid,item["episode"],item["path"],str(destination),req.mode,int(req.consent),settings["tts_engine"],settings["whisper_size"],settings["device"],int(settings["auto_timing"])))
    return {"project_id":pid,"count":len(valid),"episodes":valid,"warnings":warnings,"job_ids":job_ids,"output_dir":str(target)}

@app.get("/batch/jobs")
def jobs(project_id: str | None = None, authorization: str | None = Header(None)):
    auth(authorization)
    with connection() as db:
        if project_id:
            rows = db.execute("SELECT * FROM jobs WHERE project_id=? ORDER BY episode IS NULL, episode, output_path, created_at", (project_id,))
        else:
            rows = db.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 2000")
        return [dict(row) for row in rows]

class NeuralRedub(BaseModel):
    consent: bool = False
    voice_style: Literal["conversational","strong","weak","news","storytelling","movie","announcement","broadcaster","calm","excited","serious","sad"] | None = None

@app.post("/jobs/{job_id}/neural-redub")
async def neural_redub(job_id: str, payload: NeuralRedub, authorization: str | None=Header(None)):
    """Create a separate editable take, preserving the finished video and dialogue."""
    auth(authorization)
    if not payload.consent: raise HTTPException(400, "Confirm media and model permissions first")
    if active or queue_state["worker"] is not None or models_busy():
        raise HTTPException(409, "Wait for active processing")
    with connection() as db:
        row=db.execute("SELECT * FROM jobs WHERE id=? AND status='completed'",(job_id,)).fetchone()
        if not row: raise HTTPException(409,"Select a completed episode")
        lines=db.execute("SELECT * FROM segments WHERE job_id=? ORDER BY start",(job_id,)).fetchall()
        if not lines: raise HTTPException(409,"No saved dialogue to reuse")
        original=dict(row)
        if not original.get("output_path") or not Path(original["source_path"]).is_file():
            raise HTTPException(409,"Original source is unavailable")
        try: preflight(dict(original,tts_engine="voxcpm"),False)
        except (RuntimeError,ValueError,OSError) as exc: raise HTTPException(409,str(exc)) from exc
        jid=str(uuid.uuid4())
        out=Path(original["output_path"])
        destination=out.with_name(out.stem+"_VoxCPM2_"+jid[:8]+out.suffix)
        for key in ("created_at","updated_at"): original.pop(key,None)
        original.update(id=jid,output_path=str(destination),status="pending",stage="pending",progress=0,
                        error=None,tts_engine="voxcpm",consent=1)
        if payload.voice_style: original["voice_style"]=payload.voice_style
        db.execute("INSERT INTO jobs ("+",".join(original)+") VALUES ("+",".join("?" for _ in original)+")",tuple(original.values()))
        for line in lines:
            record=dict(line,id=str(uuid.uuid4()),job_id=jid,timing_warning=None)
            db.execute("INSERT INTO segments ("+",".join(record)+") VALUES ("+",".join("?" for _ in record)+")",tuple(record.values()))
    return {"job_id":jid,"output_path":str(destination)}

@app.get("/subtitles/{job_id}")
def subtitles(job_id: str, authorization: str | None = Header(None)):
    auth(authorization)
    with connection() as db:
        return [dict(x) for x in db.execute("SELECT * FROM segments WHERE job_id=? ORDER BY start", (job_id,))]

@app.get("/subtitles/{job_id}/rendered")
def rendered_subtitles(job_id: str, authorization: str | None = Header(None)):
    auth(authorization)
    with connection() as db:
        row = db.execute("SELECT j.status,j.subtitle_mode,p.output_dir FROM jobs j JOIN projects p ON p.id=j.project_id WHERE j.id=?", (job_id,)).fetchone()
    if row is None: raise HTTPException(404, "Episode not found")
    if row["status"] != "completed": raise HTTPException(409, "Dubbed output is not ready")
    path = Path(row["output_dir"]) / job_id / "khmer.srt"
    if row["subtitle_mode"] != "khmer" or not path.is_file(): return []
    return [{"start": r["start"], "end": r["end"], "khmer": r["text"]} for r in parse_srt(path.read_text(encoding="utf-8"))]

@app.post("/subtitles/{job_id}/detect-voices")
async def detect_voices(job_id: str, authorization: str | None=Header(None)):
    auth(authorization)
    if active or queue_state["worker"] is not None or models_busy():
        raise HTTPException(409,"Wait for active processing")
    from speaker_suggestions import suggest, casting_prefix, can_assign
    with connection() as db:
        job=db.execute("SELECT j.*,p.output_dir FROM jobs j JOIN projects p ON p.id=j.project_id WHERE j.id=?",(job_id,)).fetchone()
        if not job or job["status"] in ("completed","running"): raise HTTPException(409,"Episode is missing or locked")
        rows=[dict(r) for r in db.execute("SELECT * FROM segments WHERE job_id=? ORDER BY start,id",(job_id,))]
    if not rows: raise HTTPException(400,"Import or transcribe dialogue first")
    source=Path(job["source_path"])
    if not source.is_file(): raise HTTPException(404,"Source video missing")
    work=Path(job["output_dir"])/job_id
    stem=work/"separated"/"htdemucs"/"original"/"vocals.wav"
    marker=work/"source.json"
    stat=source.stat()
    if marker.is_file() and marker.read_text(encoding="utf-8")==f"{stat.st_size}:{stat.st_mtime_ns}" and stem.is_file(): source=stem
    active.add(job_id)
    try:
        def checkpoint():
            if job_id in cancel_requested: raise JobCancelled()
        results=await asyncio.to_thread(suggest,source,rows,casting_prefix(dict(job)),checkpoint)
        checkpoint()
        with connection() as db:
            for row in results:
                if not can_assign(row): continue
                db.execute("""UPDATE segments SET speaker=?,voice=?,cast_origin=?,cast_confidence=?,cast_note=?
                    WHERE id=? AND job_id=? AND approved=0 AND cast_origin!='manual'""",
                    (row["speaker"],row["voice"],row.get("cast_origin","unassigned"),row.get("cast_confidence"),row.get("cast_note"),row["id"],job_id))
        return {"assigned":sum(r.get("cast_origin")=="auto" for r in results),"review":sum(r.get("cast_confidence")=="low" for r in results),"preserved":sum(not can_assign(r) for r in results)}
    except JobCancelled:
        with connection() as db:
            db.execute("UPDATE jobs SET status='cancelled',stage='cancelled' WHERE id=?",(job_id,))
        raise HTTPException(409,"Voice detection cancelled")
    finally:
        cancel_requested.discard(job_id)
        active.discard(job_id)

def reconcile_review(db, job_id, edited_ids=()):
    rows=db.execute("SELECT * FROM segments WHERE job_id=? ORDER BY start,id",(job_id,)).fetchall()
    warnings=[]
    for index,row in enumerate(rows,1):
        old=row["timing_warning"]
        if is_translation_warning(old) or row["id"] in edited_ids:
            new=translation_warning(dict(row),index)
            # A corrected translation is not proof that audio now fits its slot.
            if new is None and old and not is_translation_warning(old):
                new=old
            if new != old:
                db.execute("UPDATE segments SET timing_warning=? WHERE id=? AND job_id=?",(new,row["id"],job_id))
            old=new
        if old: warnings.append(old)
    job=db.execute("SELECT status,stage FROM jobs WHERE id=?",(job_id,)).fetchone()
    if job and job["status"]=="awaiting_review" and (job["stage"]=="timing_review" or warnings):
        translation_count=sum(is_translation_warning(w) for w in warnings)
        voice_count=sum("Neural voice produced unexpectedly long speech" in w for w in warnings)
        timing_count=len(warnings)-translation_count-voice_count
        parts=[]
        if translation_count: parts.append(f"{translation_count} dialogue line(s) need translation review.")
        if voice_count: parts.append(f"{voice_count} dialogue line(s) need voice regeneration.")
        if timing_count: parts.append(f"{timing_count} dialogue line(s) need timing review.")
        db.execute("UPDATE jobs SET stage='timing_review', error=? WHERE id=?",
                   (" ".join(parts) or None,job_id))

@app.patch("/subtitles/{job_id}")
def update_subtitles(job_id: str, changes: list[SegmentPatch], authorization: str | None = Header(None)):
    auth(authorization)
    with connection() as db:
        if job_id in active: raise HTTPException(409,"Cannot edit running episode")
        job=db.execute("SELECT status FROM jobs WHERE id=?",(job_id,)).fetchone()
        if not job or job["status"]=="completed": raise HTTPException(409,"Episode is missing or completed")
        edited_ids=set()
        for item in changes:
            fields = item.model_dump(exclude_none=True, exclude={"id"})
            if not fields: continue
            if "voice" in fields and fields["voice"] not in VOICES: raise HTTPException(400, "Unknown voice")
            if "khmer" in fields: edited_ids.add(item.id)
            if "approved" in fields: fields["approved"] = int(fields["approved"])
            previous=db.execute("SELECT * FROM segments WHERE id=? AND job_id=?",(item.id,job_id)).fetchone()
            if previous is None: raise HTTPException(404,"Segment missing")
            if fields.get("end",previous["end"]) <= fields.get("start",previous["start"]): raise HTTPException(400,"Invalid timeline")
            if any(k in fields for k in ("khmer","voice","speaker","start","end")) and "approved" not in fields: fields["approved"]=0
            if "speaker" in fields or "voice" in fields:
                fields.update(cast_origin="manual",cast_confidence=None,cast_note=None)
            if "speaker" in fields and "voice" not in fields:
                cast=db.execute("SELECT c.voice FROM cast c JOIN jobs j ON j.project_id=c.project_id WHERE j.id=? AND c.speaker=?",(job_id,fields["speaker"])).fetchone()
                if cast: fields["voice"]=cast["voice"]
            sql = ", ".join(f"{key}=?" for key in fields)
            db.execute(f"UPDATE segments SET {sql} WHERE id=? AND job_id=?", (*fields.values(), item.id, job_id))
        reconcile_review(db, job_id, edited_ids)
    return {"updated": len(changes)}

async def execute(jid):
    try:
        with connection() as db:
            row = db.execute("SELECT j.*, p.output_dir FROM jobs j JOIN projects p ON p.id=j.project_id WHERE j.id=?", (jid,)).fetchone()
            if not row: return
            job = dict(row)
            segments = [dict(x) for x in db.execute("SELECT * FROM segments WHERE job_id=? ORDER BY start", (jid,))]
        def persist_segments(rows):
            with connection() as db:
                for s in rows:
                    memory=db.execute("SELECT khmer FROM translation_memory WHERE project_id=? AND chinese=?",(job["project_id"],s["chinese"])).fetchone()
                    if memory: s["khmer"]=memory["khmer"]
                    db.execute("INSERT INTO segments (id,job_id,start,end,chinese,khmer,speaker,voice,cast_origin,cast_confidence,cast_note) VALUES (?,?,?,?,?,?,?,?,?,?,?)", (str(uuid.uuid4()),jid,s["start"],s["end"],s["chinese"],s["khmer"],s.get("speaker","SPEAKER_001"),s.get("voice","male"),s.get("cast_origin","unassigned"),s.get("cast_confidence"),s.get("cast_note")))
                return [dict(x) for x in db.execute("SELECT * FROM segments WHERE job_id=? ORDER BY start",(jid,))]
        def report(stage,progress):
            if jid in cancel_requested: raise JobCancelled()
            announce(jid,stage,progress)
        result = await process_job(job, segments, report, persist_segments)
        with connection() as db:
            db.execute("UPDATE segments SET timing_warning=NULL WHERE job_id=?", (jid,))
            for segment in result.get("segments",[]):
                if segment.get("id"): db.execute("UPDATE segments SET start=?,end=?,khmer=?,approved=?,speaker=?,voice=?,cast_origin=?,cast_confidence=?,cast_note=? WHERE id=? AND job_id=?",(segment["start"],segment["end"],segment["khmer"],segment.get("approved",0),segment.get("speaker","SPEAKER_001"),segment.get("voice","male"),segment.get("cast_origin","unassigned"),segment.get("cast_confidence"),segment.get("cast_note"),segment["id"],jid))
            if result.get("review_required"):
                issues = result.get("timing_issues", [])
                for issue in issues:
                    db.execute("UPDATE segments SET timing_warning=? WHERE id=? AND job_id=?", (issue["message"], issue["id"], jid))
                message = f"{len(issues)} dialogue line(s) need translation review." if any(i.get("kind")=="translation" for i in issues) else f"{len(issues)} dialogue line(s) need voice regeneration. Open the episode to retry the same cast voice." if any(i.get("kind")=="voice_duration" for i in issues) else f"{len(issues)} dialogue line(s) need timing review. Open the episode to see the invalid source timestamps and exact video duration." if any(i.get("kind")=="source_timing" for i in issues) else f"{len(issues)} dialogue line(s) need timing review. Automatic recovery could not fit these lines safely. Open the episode to see each line’s measured speech and available time." if issues else None
                db.execute("UPDATE jobs SET status='awaiting_review',stage=?,progress=?,error=? WHERE id=?", ("timing_review" if issues else "awaiting_review", .50 if any(i.get("kind")=="source_timing" for i in issues) else .80 if issues else .50, message, jid))
            else:
                db.execute("UPDATE jobs SET status='completed',stage='completed',progress=1,error=NULL WHERE id=?",(jid,))
    except JobCancelled:
        with connection() as db: db.execute("UPDATE jobs SET status='cancelled',stage='cancelled' WHERE id=?",(jid,))
    except asyncio.CancelledError:
        with connection() as db: db.execute("UPDATE jobs SET status='interrupted', stage='interrupted' WHERE id=?", (jid,))
        raise
    except Exception as exc:
        with connection() as db: db.execute("UPDATE jobs SET status='failed', error=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (str(exc)[:1500], jid))
    finally:
        active.discard(jid)
        cancel_requested.discard(jid)


@app.get("/batch/status")
def batch_status(authorization: str | None = Header(None)):
    auth(authorization)
    running = queue_state["worker"] is not None and not queue_state["worker"].done()
    return {"running": running, "busy": bool(running or active or models_busy()), "paused": queue_state["paused"], "active_jobs": list(active)}

async def queue_loop(project_id=None, eligible_ids=None):
    try:
        while not queue_state["paused"]:
            with connection() as db:
                row = db.execute(
                    """SELECT j.id FROM jobs j
                       WHERE j.status IN ('pending','interrupted','ready') AND (? IS NULL OR project_id=?)
                       ORDER BY j.created_at, j.project_id, j.episode IS NULL, j.episode, j.output_path""", (project_id,project_id)
                ).fetchall()
                row = next((r for r in row if eligible_ids is None or r["id"] in eligible_ids), None)
            if row is None:
                break
            job_id = row["id"]
            with connection() as db:
                db.execute("UPDATE jobs SET status='running', error=NULL WHERE id=?", (job_id,))
            active.add(job_id)
            await execute(job_id)
    finally:
        queue_state["worker"] = None

def check_start(db, rows, consent):
    # Validate before changing queue state. Consent is never inferred from import.
    permission=db.execute("SELECT value FROM preferences WHERE key='media_ai_permissions_v1'").fetchone()
    if not consent and permission and permission["value"]=="false":
        raise HTTPException(400,"Confirm AI model and media permissions in Settings before processing.")
    for row in rows:
        if not consent and not row["consent"]:
            raise HTTPException(400, "Confirm AI model and media permissions in Settings before processing.")
        needs_transcription = not db.execute("SELECT 1 FROM segments WHERE job_id=? LIMIT 1",(row["id"],)).fetchone()
        try:
            preflight(dict(row), needs_transcription)
        except (ValueError, RuntimeError, OSError) as exc:
            raise HTTPException(409, f"{Path(row['source_path']).name}: {exc}") from exc
    if consent:
        db.executemany("UPDATE jobs SET consent=1 WHERE id=?", [(r["id"],) for r in rows])

@app.post("/batch/start")
async def start_queue(authorization: str | None = Header(None),project_id: str | None=None,consent: bool=False):
    auth(authorization)
    if active or models_busy():
        raise HTTPException(409, "An AI operation is already processing")
    if queue_state["worker"] is not None and not queue_state["worker"].done():
        raise HTTPException(409, "Batch queue already running")
    with connection() as db:
        rows=db.execute("SELECT * FROM jobs WHERE status IN ('pending','interrupted','ready') AND (? IS NULL OR project_id=?)",(project_id,project_id)).fetchall()
        if not rows:
            # A review hold is not a failed queue operation. Return an actionable
            # result even if the renderer had a stale ready/paused snapshot.
            review=db.execute(
                "SELECT id FROM jobs WHERE status='awaiting_review' AND (? IS NULL OR project_id=?) ORDER BY created_at, episode, id LIMIT 1",
                (project_id,project_id)).fetchone()
            return {"status":"review_required","job_id":review["id"]} if review else {"status":"idle"}
        check_start(db, rows, consent)
        eligible_ids={r["id"] for r in rows}
    queue_state["paused"] = False
    queue_state["worker"] = asyncio.create_task(queue_loop(project_id, eligible_ids))
    return {"status": "started"}

@app.post("/batch/requeue-failed")
async def requeue_failed(project_id: str | None=None, authorization: str | None=Header(None)):
    auth(authorization)
    if active or queue_state["worker"] is not None or models_busy(): raise HTTPException(409,"Wait for active processing")
    with connection() as db:
        result=db.execute("UPDATE jobs SET status='pending',stage='pending',error=NULL WHERE status IN ('failed','interrupted') AND (? IS NULL OR project_id=?)",(project_id,project_id))
        count=result.rowcount
    return {"requeued":count}

@app.post("/batch/pause")
def pause_queue(authorization: str | None = Header(None)):
    auth(authorization)
    queue_state["paused"] = True
    return {"status": "pausing_after_current_episode"}

@app.post("/batch/resume")
async def resume_queue(authorization: str | None = Header(None),project_id: str | None=None,consent: bool=False):
    return await start_queue(authorization,project_id,consent)

@app.post("/batch/start/{job_id}")
async def start_job(job_id: str, authorization: str | None = Header(None),consent: bool=False):
    auth(authorization)
    if active or queue_state["worker"] is not None or models_busy(): raise HTTPException(409, "Another AI job is already active")
    with connection() as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row: raise HTTPException(404, "Job not found")
        if row["status"] == "completed": raise HTTPException(409, "Already completed")
        check_start(db, [row], consent)
        db.execute("UPDATE jobs SET status='running',error=NULL WHERE id=?", (job_id,))
    active.add(job_id)
    asyncio.create_task(execute(job_id))
    return {"job_id": job_id, "status": "running"}

@app.post("/batch/retry/{job_id}")
async def retry(job_id: str, authorization: str | None = Header(None),consent: bool=False):
    return await start_job(job_id, authorization,consent)

class RenderSettings(BaseModel):
    bg_volume: float = Field(ge=0,le=1)
    watermark: str | None = None
    wm_x: float = Field(default=.95,ge=0,le=1)
    wm_y: float = Field(default=.05,ge=0,le=1)
    wm_scale: float = Field(default=.15,ge=.01,le=1)
    wm_opacity: float = Field(default=1,ge=0,le=1)
    subtitle_mode: str = "khmer"
    ducking: bool=False
    export_quality: Literal["source","high","standard","compact","mobile"]="source"
    audio_bitrate: Literal[128,192,256,320]=192
    voxcpm_steps: Literal[10,20] | None=None

@app.patch("/jobs/{job_id}/settings")
def set_settings(job_id: str, settings: RenderSettings, authorization: str | None=Header(None)):
    auth(authorization)
    if job_id in active: raise HTTPException(409,"Episode running")
    if settings.watermark:
        p=Path(settings.watermark)
        if not p.is_file() or p.suffix.lower() not in {".png",".jpg",".jpeg",".webp"}: raise HTTPException(400,"Invalid logo")
    if settings.subtitle_mode not in {"khmer","none"}: raise HTTPException(400,"Invalid subtitle mode")
    fields=settings.model_dump()
    if fields["voxcpm_steps"] is None: fields.pop("voxcpm_steps")
    with connection() as db:
        cursor=db.execute("UPDATE jobs SET "+", ".join(f"{k}=?" for k in fields)+" WHERE id=? AND status NOT IN ('running','completed','cancelled')",(*fields.values(),job_id))
        if not cursor.rowcount: raise HTTPException(404,"Episode not found")
    return fields

@app.post("/batch/approve/{job_id}")
def approve_job(job_id: str, authorization: str | None=Header(None)):
    auth(authorization)
    if job_id in active: raise HTTPException(409,"Episode running")
    with connection() as db:
        job=db.execute("SELECT status FROM jobs WHERE id=?",(job_id,)).fetchone()
        if not job or job["status"] not in ("awaiting_review","failed","ready"): raise HTTPException(409,"Episode is not awaiting review")
        rows=db.execute("SELECT * FROM segments WHERE job_id=?",(job_id,)).fetchall()
        if not rows or any(not r["khmer"].strip() for r in rows): raise HTTPException(400,"Missing translated dialogue")
        if any(translation_problem(dict(r)) for r in rows): raise HTTPException(400,"Invalid Khmer translation detected; correct the flagged lines before approving.")
        project_id=db.execute("SELECT project_id FROM jobs WHERE id=?",(job_id,)).fetchone()[0]
        for row in rows:
            if row["chinese"].strip(): db.execute("INSERT INTO translation_memory VALUES (?,?,?) ON CONFLICT(project_id,chinese) DO UPDATE SET khmer=excluded.khmer",(project_id,row["chinese"],row["khmer"]))
        db.execute("UPDATE segments SET approved=1 WHERE job_id=?",(job_id,))
        db.execute("UPDATE jobs SET status='ready',stage='ready',error=NULL WHERE id=?",(job_id,))
    return {"status":"ready"}

@app.post("/batch/cancel/{job_id}")
async def cancel_job(job_id: str, authorization: str | None=Header(None)):
    auth(authorization)
    if job_id in active:
        cancel_requested.add(job_id)
        return {"status":"cancelling_at_next_stage"}
    with connection() as db:
        cursor=db.execute("UPDATE jobs SET status='cancelled',stage='cancelled' WHERE id=? AND status!='completed'",(job_id,))
        if not cursor.rowcount: raise HTTPException(409,"Cannot cancel episode")
    return {"status":"cancelled"}

class CastEntry(BaseModel):
    speaker: str=Field(min_length=1,max_length=100)
    voice: str

@app.get("/projects/{project_id}/cast")
def get_cast(project_id: str, authorization: str|None=Header(None)):
    auth(authorization)
    with connection() as db:
        return [dict(r) for r in db.execute("SELECT speaker,voice FROM cast WHERE project_id=? ORDER BY speaker",(project_id,))]

@app.put("/projects/{project_id}/cast")
def set_cast(project_id: str, entry: CastEntry, authorization: str|None=Header(None)):
    auth(authorization)
    if entry.voice not in VOICES: raise HTTPException(400,"Unknown voice")
    with connection() as db:
        if not db.execute("SELECT 1 FROM projects WHERE id=?",(project_id,)).fetchone(): raise HTTPException(404,"Project missing")
        db.execute("INSERT INTO cast VALUES (?,?,?) ON CONFLICT(project_id,speaker) DO UPDATE SET voice=excluded.voice",(project_id,entry.speaker,entry.voice))
        # Apply only to unapproved segments of inactive jobs; never replace locked approvals.
        db.execute("""UPDATE segments SET voice=?,cast_origin='manual',cast_confidence=NULL,cast_note=NULL WHERE speaker=? AND approved=0 AND job_id IN
            (SELECT id FROM jobs WHERE project_id=? AND status NOT IN ('running','completed','cancelled'))""",(entry.voice,entry.speaker,project_id))
    return entry.model_dump()

class CharacterLock(BaseModel):
    speaker: str = Field(min_length=1,max_length=100)
    name: str = Field(min_length=1,max_length=100)
    voice: str

@app.post("/subtitles/{job_id}/lock-character")
def lock_character(job_id: str, entry: CharacterLock, authorization: str | None=Header(None)):
    auth(authorization)
    if entry.voice not in VOICES or not entry.name.strip(): raise HTTPException(400,"Choose a valid name and voice")
    if active or queue_state["worker"] is not None or models_busy(): raise HTTPException(409,"Wait for active processing")
    with connection() as db:
        job=db.execute("SELECT project_id,status FROM jobs WHERE id=?",(job_id,)).fetchone()
        if not job or job["status"] in ("running","completed"): raise HTTPException(409,"Create an editable take first")
        name=entry.name.strip()
        # Explicit user action updates the whole selected group, including
        # approvals (which are reset so changed audio can be reviewed).
        result=db.execute("""UPDATE segments SET speaker=?,voice=?,approved=0,cast_origin='manual',
            cast_confidence=NULL,cast_note=NULL WHERE job_id=? AND speaker=?""",
            (name,entry.voice,job_id,entry.speaker))
        if not result.rowcount: raise HTTPException(404,"Character group not found")
        # Same named character within the episode must have the same voice.
        db.execute("""UPDATE segments SET voice=?,approved=0,cast_origin='manual',cast_confidence=NULL,cast_note=NULL
            WHERE job_id=? AND speaker=?""",(entry.voice,job_id,name))
        db.execute("INSERT INTO cast VALUES (?,?,?) ON CONFLICT(project_id,speaker) DO UPDATE SET voice=excluded.voice",
                   (job["project_id"],name,entry.voice))
    return {"updated":result.rowcount,"speaker":name,"voice":entry.voice}

@app.get("/projects/{project_id}/translation-memory")
def get_memory(project_id: str, authorization: str|None=Header(None)):
    auth(authorization)
    with connection() as db:
        return [dict(r) for r in db.execute("SELECT chinese,khmer FROM translation_memory WHERE project_id=?",(project_id,))]

class SrtImport(BaseModel):
    text: str = Field(max_length=2_000_000)
    language: str = "khmer"

@app.post("/subtitles/{job_id}/import")
def import_subtitles(job_id: str, payload: SrtImport, authorization: str | None=Header(None)):
    auth(authorization)
    if job_id in active: raise HTTPException(409,"Episode running")
    if payload.language not in ("khmer","chinese"): raise HTTPException(400,"Invalid language")
    try: rows=parse_srt(payload.text)
    except ValueError as exc: raise HTTPException(400,str(exc))
    with connection() as db:
        if not db.execute("SELECT 1 FROM jobs WHERE id=?",(job_id,)).fetchone(): raise HTTPException(404,"Episode not found")
        if db.execute("SELECT 1 FROM segments WHERE job_id=?",(job_id,)).fetchone(): raise HTTPException(409,"Import only into an empty episode to protect edits")
        for r in rows:
            db.execute(f"INSERT INTO segments (id,job_id,start,end,{payload.language}) VALUES (?,?,?,?,?)",(str(uuid.uuid4()),job_id,r["start"],r["end"],r["text"]))
        db.execute("UPDATE jobs SET status='awaiting_review',stage='awaiting_review' WHERE id=?",(job_id,))
    return {"count":len(rows)}

@app.get("/subtitles/{job_id}/export")
def export_subtitles(job_id: str, language: str="khmer", authorization: str | None=Header(None)):
    auth(authorization)
    if language not in ("khmer","chinese"): raise HTTPException(400,"Invalid language")
    return {"text":export_srt(subtitles(job_id,authorization),language)}

class VoicePreview(BaseModel):
    text: str=Field(min_length=1,max_length=500)
    voice: str
    consent: bool=False
    job_id: str | None=None
    tts_engine: Literal["edge","gguf","voxcpm"] | None=None
    voice_style: Literal["conversational","strong","weak","news","storytelling","movie","announcement","broadcaster","calm","excited","serious","sad"] | None=None

@app.post("/voices/preview")
async def preview_voice(payload: VoicePreview, authorization: str | None=Header(None)):
    auth(authorization)
    return await generate_preview(payload)

async def generate_preview(payload, reserved=False):
    if not payload.consent or payload.voice not in VOICES: raise HTTPException(400,"Consent and valid voice required")
    target=ROOT/"previews"/(str(uuid.uuid4())+".wav")
    if not reserved and (active or queue_state["worker"] is not None or models_busy()): raise HTTPException(409,"Wait for active processing")
    settings=ai_defaults()
    if payload.job_id:
        with connection() as db:
            row=db.execute("SELECT tts_engine,device,voxcpm_steps,voice_style FROM jobs WHERE id=?",(payload.job_id,)).fetchone()
            if not row: raise HTTPException(404,"Episode not found")
            settings=dict(row)
    if payload.tts_engine: settings={**settings,"tts_engine":payload.tts_engine}
    if payload.voice_style: settings={**settings,"voice_style":payload.voice_style}
    try: preflight(settings, False)
    except (RuntimeError, ValueError, OSError) as exc: raise HTTPException(409,str(exc)) from exc
    active.add("voice-preview")
    import base64
    try:
        async with VoiceSession(settings) as session:
            await session.speak(payload.text,target,payload.voice)
        return {"audio":"data:audio/wav;base64,"+base64.b64encode(target.read_bytes()).decode(),"engine":settings["tts_engine"]}
    except (ValueError,RuntimeError,OSError,asyncio.TimeoutError) as exc:
        raise HTTPException(422,str(exc)[:400] or "Voice preview timed out") from exc
    finally:
        target.unlink(missing_ok=True)
        active.discard("voice-preview")

# The desktop IPC has a 90-second HTTP deadline. Long inference runs
# independently of that request, with a bounded task and explicit cancellation.
preview_tasks = {}

@app.post("/voices/preview/start")
async def start_preview(payload: VoicePreview, authorization: str | None=Header(None)):
    auth(authorization)
    if not payload.consent or payload.voice not in VOICES: raise HTTPException(400,"Consent and valid voice required")
    if active or queue_state["worker"] is not None or models_busy(): raise HTTPException(409,"Wait for active processing")
    preview_tasks.clear()  # at most one active preview, discard prior audio
    pid=str(uuid.uuid4())
    state={"status":"generating"}
    preview_tasks[pid]=state
    active.add("voice-preview")
    async def work():
        try:
            result=await asyncio.wait_for(generate_preview(payload,reserved=True),660)
            state.update(status="completed",**result)
        except asyncio.CancelledError:
            state.update(status="cancelled")
        except Exception as exc:
            state.update(status="failed",error=str(getattr(exc,"detail",None) or exc or "Voice preview timed out")[:400])
        finally:
            active.discard("voice-preview")
    task=asyncio.create_task(work())
    state["task"]=task
    return {"id":pid}

@app.get("/voices/preview/status/{preview_id}")
async def preview_status(preview_id: str, authorization: str | None=Header(None)):
    auth(authorization)
    state=preview_tasks.get(preview_id)
    if state is None: raise HTTPException(404,"Preview expired")
    return {k:v for k,v in state.items() if k!="task"}

@app.post("/voices/preview/cancel/{preview_id}")
async def cancel_preview(preview_id: str, authorization: str | None=Header(None)):
    auth(authorization)
    state=preview_tasks.get(preview_id)
    if state is None: raise HTTPException(404,"Preview expired")
    if state["status"]=="generating":
        state["task"].cancel()
        try: await state["task"]
        except asyncio.CancelledError: pass
        state.update(status="cancelled")
        active.discard("voice-preview")
    return {"status":state["status"]}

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
