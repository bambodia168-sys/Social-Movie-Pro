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
        db.execute("UPDATE jobs SET status='interrupted', stage='interrupted' WHERE status='running'")
