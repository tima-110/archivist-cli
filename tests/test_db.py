import pytest
import sqlite3
import datetime
from pathlib import Path
from archivist.db import initialize_db, add_file_record, get_file_by_hash, start_ingest_run, update_ingest_run, finish_ingest_run

@pytest.fixture
def db_conn(tmp_path):
    """Provides a fresh SQLite connection using a temporary file."""
    db_file = tmp_path / "test_archivist.db"
    conn = initialize_db(db_file)
    yield conn
    conn.close()

def test_initialize_db_schema(db_conn):
    """Verify that tables and indexes are created correctly."""
    cursor = db_conn.cursor()
    
    # Check tables
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = {row[0] for row in cursor.fetchall()}
    assert "files" in tables
    assert "ingest_runs" in tables
    
    # Check indexes
    cursor.execute("SELECT name FROM sqlite_master WHERE type='index';")
    indexes = {row[0] for row in cursor.fetchall()}
    assert "idx_sha256" in indexes
    assert "idx_source" in indexes
    assert "idx_ingested" in indexes

def test_add_and_get_file_record(db_conn):
    """Verify adding and retrieving a file record."""
    file_data = {
        "sha256": "fake-hash-123",
        "repo_path": "repo/file.txt",
        "original_name": "file.txt",
        "size_bytes": 1024,
        "mime_type": "text/plain",
        "source_name": "main_source",
        "source_path": "/home/user/file.txt",
        "file_mtime": 1616666666.0,
        "file_ctime": 1616666660.0
    }
    
    add_file_record(db_conn, file_data)
    
    # Retrieve it
    record = get_file_by_hash(db_conn, "fake-hash-123")
    assert record is not None
    assert record["sha256"] == "fake-hash-123"
    assert record["repo_path"] == "repo/file.txt"
    assert record["size_bytes"] == 1024
    assert record["ingested_at"] is not None
    # Verify we can parse the timestamp
    datetime.datetime.fromisoformat(record["ingested_at"])

def test_duplicate_sha256_uniqueness(db_conn):
    """Verify that adding a file with a duplicate SHA-256 hash raises an error."""
    file_data = {
        "sha256": "duplicate-hash",
        "repo_path": "repo/file1.txt",
        "original_name": "file1.txt",
        "size_bytes": 1024,
        "source_name": "source",
        "source_path": "/path/file1.txt"
    }
    
    add_file_record(db_conn, file_data)
    
    # Try adding again with the same SHA-256 but different other fields
    file_data_2 = file_data.copy()
    file_data_2["repo_path"] = "repo/file2.txt"
    
    with pytest.raises(sqlite3.IntegrityError):
        add_file_record(db_conn, file_data_2)

def test_ingest_run_lifecycle(db_conn):
    """Verify the lifecycle of an ingest run: start, update, finish."""
    source_name = "test_source"
    
    # 1. Start run
    run_id = start_ingest_run(db_conn, source_name)
    assert run_id > 0
    
    # Check initial state
    cursor = db_conn.cursor()
    cursor.execute("SELECT * FROM ingest_runs WHERE id = ?", (run_id,))
    run = cursor.fetchone()
    assert run["source_name"] == source_name
    assert run["status"] == "running"
    assert run["finished_at"] is None
    
    # 2. Update run
    stats = {
        "files_scanned": 10,
        "files_ingested": 8,
        "files_skipped": 2,
        "bytes_ingested": 10240,
        "errors": 1
    }
    update_ingest_run(db_conn, run_id, stats)
    
    cursor.execute("SELECT * FROM ingest_runs WHERE id = ?", (run_id,))
    run = cursor.fetchone()
    for key, value in stats.items():
        assert run[key] == value
        
    # 3. Finish run
    finish_ingest_run(db_conn, run_id, "complete")
    
    cursor.execute("SELECT * FROM ingest_runs WHERE id = ?", (run_id,))
    run = cursor.fetchone()
    assert run["status"] == "complete"
    assert run["finished_at"] is not None
    datetime.datetime.fromisoformat(run["finished_at"])
