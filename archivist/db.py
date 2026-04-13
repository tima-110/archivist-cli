import sqlite3
import datetime
from pathlib import Path
from typing import Dict, Any, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    sha256          TEXT NOT NULL UNIQUE,
    repo_path       TEXT NOT NULL,           -- path relative to repository root
    original_name   TEXT NOT NULL,
    size_bytes      INTEGER NOT NULL,
    mime_type       TEXT,
    source_name     TEXT NOT NULL,           -- name field from config source
    source_path     TEXT NOT NULL,           -- original path/url on source
    source_relative_path TEXT,               -- path relative to source root at ingest time
    file_mtime      REAL,                    -- original file mtime (Unix timestamp)
    file_ctime      REAL,                    -- original file ctime
    ingested_at     TEXT NOT NULL,           -- ISO8601 UTC
    is_duplicate    INTEGER NOT NULL DEFAULT 0,   -- 1 if this was a duplicate at ingest time
    duplicate_of    TEXT,                    -- sha256 of the canonical copy if duplicate
    cleanup_flagged INTEGER NOT NULL DEFAULT 0,   -- 1 if flagged for source cleanup
    cleanup_done    INTEGER NOT NULL DEFAULT 0    -- 1 if source file has been deleted
);

CREATE INDEX IF NOT EXISTS idx_sha256 ON files(sha256);
CREATE INDEX IF NOT EXISTS idx_source ON files(source_name, source_path);
CREATE INDEX IF NOT EXISTS idx_ingested ON files(ingested_at);

CREATE TABLE IF NOT EXISTS ingest_runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    source_name     TEXT NOT NULL,
    started_at      TEXT NOT NULL,
    finished_at     TEXT,
    files_scanned   INTEGER DEFAULT 0,
    files_ingested  INTEGER DEFAULT 0,
    files_skipped   INTEGER DEFAULT 0,
    files_duplicate INTEGER DEFAULT 0,
    bytes_ingested  INTEGER DEFAULT 0,
    errors          INTEGER DEFAULT 0,
    status          TEXT DEFAULT 'running'   -- 'running' | 'complete' | 'failed' | 'interrupted'
);
"""

def add_file_record(conn: sqlite3.Connection, file_data: Dict[str, Any]) -> None:
    """Add a file record to the database."""
    # Ensure ingested_at is set if not provided
    if 'ingested_at' not in file_data:
        file_data['ingested_at'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    
    columns = ', '.join(file_data.keys())
    placeholders = ', '.join(['?'] * len(file_data))
    query = f"INSERT INTO files ({columns}) VALUES ({placeholders})"
    
    with conn:
        conn.execute(query, list(file_data.values()))

def get_file_by_hash(conn: sqlite3.Connection, sha256: str) -> Optional[sqlite3.Row]:
    """Retrieve a file record by its SHA256 hash."""
    cursor = conn.execute("SELECT * FROM files WHERE sha256 = ?", (sha256,))
    return cursor.fetchone()

def get_file_by_repo_path(conn: sqlite3.Connection, repo_path: str) -> Optional[sqlite3.Row]:
    """Retrieve a non-duplicate file record by its repo_path."""
    cursor = conn.execute(
        "SELECT * FROM files WHERE repo_path = ? AND is_duplicate = 0 LIMIT 1",
        (repo_path,)
    )
    return cursor.fetchone()

def update_repo_path(conn: sqlite3.Connection, old_path: str, new_path: str) -> None:
    """Update the repo_path of a file record (used during collision resolution)."""
    with conn:
        conn.execute("UPDATE files SET repo_path = ? WHERE repo_path = ?", (new_path, old_path))

def start_ingest_run(conn: sqlite3.Connection, source_name: str) -> int:
    """Start an ingest run and return the run_id."""
    started_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    query = "INSERT INTO ingest_runs (source_name, started_at) VALUES (?, ?)"
    
    with conn:
        cursor = conn.execute(query, (source_name, started_at))
        return cursor.lastrowid

def update_ingest_run(conn: sqlite3.Connection, run_id: int, stats: Dict[str, int]) -> None:
    """Update statistics for an ongoing ingest run."""
    if not stats:
        return
        
    set_clause = ', '.join([f"{key} = ?" for key in stats.keys()])
    values = list(stats.values())
    values.append(run_id)
    
    query = f"UPDATE ingest_runs SET {set_clause} WHERE id = ?"
    
    with conn:
        conn.execute(query, values)

def finish_ingest_run(conn: sqlite3.Connection, run_id: int, status: str) -> None:
    """Mark an ingest run as finished with a final status and completion time."""
    finished_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    query = "UPDATE ingest_runs SET finished_at = ?, status = ? WHERE id = ?"
    
    with conn:
        conn.execute(query, (finished_at, status, run_id))

def initialize_db(db_path: str | Path) -> sqlite3.Connection:
    """Initialize the SQLite database with the required tables and indexes."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    with conn:
        conn.executescript(SCHEMA)

    # Migration: add source_relative_path column if missing
    try:
        conn.execute("ALTER TABLE files ADD COLUMN source_relative_path TEXT")
    except sqlite3.OperationalError:
        pass  # Column already exists

    return conn
