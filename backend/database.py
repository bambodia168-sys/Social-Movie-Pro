import sqlite3
from contextlib import contextmanager
from config import DATABASE

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS projects (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, source_dir TEXT NOT NULL,
 output_dir TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS jobs (
 id TEXT PRIMARY KEY, project_id TEXT NOT NULL, episode INTEGER,
 source_path TEXT NOT NULL, output_path TEXT, status TEXT NOT NULL DEFAULT 'pending',
 stage TEXT NOT NULL DEFAULT 'pending', progress REAL NOT NULL DEFAULT 0,
 error TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(project_id) REFERENCES projects(id)
);
CREATE TABLE IF NOT EXISTS segments (
 id TEXT PRIMARY KEY, job_id TEXT NOT NULL, start REAL NOT NULL, end REAL NOT NULL,
 chinese TEXT NOT NULL DEFAULT '', khmer TEXT NOT NULL DEFAULT '',
 speaker TEXT NOT NULL DEFAULT 'SPEAKER_001', voice TEXT NOT NULL DEFAULT 'male',
 approved INTEGER NOT NULL DEFAULT 0, FOREIGN KEY(job_id) REFERENCES jobs(id)
);
CREATE TABLE IF NOT EXISTS preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

@contextmanager
def connection():
    db = sqlite3.connect(str(DATABASE), timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

def init():
    with connection() as db:
        db.executescript(SCHEMA)
        columns = {row[1] for row in db.execute("PRAGMA table_info(jobs)")}
        for key, definition in {"voice_style": "TEXT NOT NULL DEFAULT 'conversational'", "voxcpm_steps": "INTEGER NOT NULL DEFAULT 10", "auto_timing": "INTEGER NOT NULL DEFAULT 1", "tts_engine": "TEXT NOT NULL DEFAULT 'edge'", "whisper_size": "TEXT NOT NULL DEFAULT 'medium'", "device": "TEXT NOT NULL DEFAULT 'auto'", "mode": "TEXT NOT NULL DEFAULT 'review'", "bg_volume": "REAL NOT NULL DEFAULT 0.55", "watermark": "TEXT", "wm_x": "REAL NOT NULL DEFAULT 0.95", "wm_y": "REAL NOT NULL DEFAULT 0.05", "wm_scale": "REAL NOT NULL DEFAULT 0.15", "wm_opacity": "REAL NOT NULL DEFAULT 1", "consent": "INTEGER NOT NULL DEFAULT 0", "subtitle_mode": "TEXT NOT NULL DEFAULT 'khmer'", "ducking": "INTEGER NOT NULL DEFAULT 0", "export_quality": "TEXT NOT NULL DEFAULT 'source'", "audio_bitrate": "INTEGER NOT NULL DEFAULT 192"}.items():
            if key not in columns:
                db.execute(f"ALTER TABLE jobs ADD COLUMN {key} {definition}")
        segment_columns = {row[1] for row in db.execute("PRAGMA table_info(segments)")}
        if "timing_warning" not in segment_columns:
            db.execute("ALTER TABLE segments ADD COLUMN timing_warning TEXT")
        if "cast_origin" not in segment_columns:
            db.execute("ALTER TABLE segments ADD COLUMN cast_origin TEXT NOT NULL DEFAULT 'unassigned'")
            db.execute("UPDATE segments SET cast_origin='manual' WHERE (speaker!='SPEAKER_001' OR voice!='male') AND speaker NOT LIKE 'Suggested group %'")
        for key in ("cast_confidence","cast_note"):
            if key not in segment_columns:
                db.execute(f"ALTER TABLE segments ADD COLUMN {key} TEXT")
        db.execute("CREATE TABLE IF NOT EXISTS cast (project_id TEXT NOT NULL, speaker TEXT NOT NULL, voice TEXT NOT NULL, PRIMARY KEY(project_id,speaker))")
        db.execute("CREATE TABLE IF NOT EXISTS translation_memory (project_id TEXT NOT NULL, chinese TEXT NOT NULL, khmer TEXT NOT NULL, PRIMARY KEY(project_id,chinese))")
        db.execute("UPDATE jobs SET status='interrupted', stage='interrupted' WHERE status='running'")
