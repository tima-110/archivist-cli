import pytest
import sqlite3
import shutil
import os
import datetime
from pathlib import Path
from unittest.mock import patch, MagicMock

from archivist import db, ingestor, hasher

@pytest.fixture
def db_conn(tmp_path):
    """Provides a fresh SQLite connection using a temporary file."""
    db_file = tmp_path / "test_archivist.db"
    conn = db.initialize_db(db_file)
    yield conn
    conn.close()

@pytest.fixture
def repo_root(tmp_path):
    """Provides a temporary repository root directory."""
    repo = tmp_path / "Archive"
    repo.mkdir()
    return repo

@pytest.fixture
def source_dir(tmp_path):
    """Provides a temporary source directory for files to ingest."""
    src = tmp_path / "source"
    src.mkdir()
    return src

@pytest.fixture
def config(repo_root):
    """Provides a basic configuration dictionary."""
    return {
        "repository": {
            "root": str(repo_root)
        },
        "ingest": {
            "layout": "type_year"
        }
    }

def test_ingest_canonical(db_conn, repo_root, source_dir, config):
    """Test canonical file ingestion (first occurrence)."""
    # Arrange
    source_file = source_dir / "test.txt"
    source_file.write_text("hello world")
    source_name = "test_source"
    run_id = 1
    
    # Act
    success = ingestor.ingest_file(db_conn, source_file, config, source_name, run_id)
    
    # Assert
    assert success is True
    
    # Check if file exists in repo
    source_hash = hasher.compute_sha256(source_file)
    record = db.get_file_by_hash(db_conn, source_hash)
    assert record is not None
    assert record["is_duplicate"] == 0
    assert record["duplicate_of"] is None
    
    dest_path = repo_root / record["repo_path"]
    assert dest_path.exists()
    assert dest_path.read_text() == "hello world"
    assert record["original_name"] == "test.txt"

def test_ingest_duplicate_content(db_conn, repo_root, source_dir, config):
    """Test duplicate file ingestion (same content, different source/path)."""
    # Arrange
    content = "same content"
    source_file1 = source_dir / "file1.txt"
    source_file1.write_text(content)
    
    source_file2 = source_dir / "file2.txt"
    source_file2.write_text(content)
    
    source_name = "test_source"
    run_id = 1
    
    # 1. Ingest first file (canonical)
    ingestor.ingest_file(db_conn, source_file1, config, source_name, run_id)
    source1_hash = hasher.compute_sha256(source_file1)
    canonical_record = db.get_file_by_hash(db_conn, source1_hash)
    
    # 2. Ingest second file (duplicate content)
    success = ingestor.ingest_file(db_conn, source_file2, config, source_name, run_id)
    
    # Assert
    assert success is True
    
    # Check DB for duplicate record
    # The duplicate record has a special SHA256 in the DB as implemented in ingestor.py:
    # duplicate_record_sha256 = f"dup:{source_sha256}:{source_name}:{abs_source_path}"
    abs_source_path2 = str(source_file2.absolute())
    dup_sha256 = f"dup:{source1_hash}:{source_name}:{abs_source_path2}"
    record = db.get_file_by_hash(db_conn, dup_sha256)
    
    assert record is not None
    assert record["is_duplicate"] == 1
    assert record["duplicate_of"] == source1_hash
    assert record["repo_path"] == canonical_record["repo_path"]
    
    # Verify only one file exists in repo (for these two ingests)
    repo_files = [f for f in repo_root.glob("**/*") if f.is_file()]
    assert len(repo_files) == 1

def test_ingest_duplicate_idempotency(db_conn, repo_root, source_dir, config):
    """Test idempotency for duplicate records (different path, same content, ingested twice)."""
    # Arrange
    content = "same content"
    source_file1 = source_dir / "file1.txt"
    source_file1.write_text(content)
    
    source_file2 = source_dir / "file2.txt"
    source_file2.write_text(content)
    
    source_name = "test_source"
    run_id = 1
    
    # 1. Ingest first file (canonical)
    ingestor.ingest_file(db_conn, source_file1, config, source_name, run_id)
    
    # 2. Ingest second file (duplicate content) - first time
    ingestor.ingest_file(db_conn, source_file2, config, source_name, run_id)
    
    # 3. Ingest second file again - should be handled gracefully (True)
    success = ingestor.ingest_file(db_conn, source_file2, config, source_name, run_id)
    
    # Assert
    assert success is True
    # The record should still exist
    source1_hash = hasher.compute_sha256(source_file1)
    abs_source_path2 = str(source_file2.absolute())
    dup_sha256 = f"dup:{source1_hash}:{source_name}:{abs_source_path2}"
    record = db.get_file_by_hash(db_conn, dup_sha256)
    assert record is not None

def test_ingest_idempotency(db_conn, repo_root, source_dir, config):
    """Test idempotency (same source/path, same content skip)."""
    # Arrange
    source_file = source_dir / "test.txt"
    source_file.write_text("hello world")
    source_name = "test_source"
    run_id = 1
    
    # 1. Ingest first time
    ingestor.ingest_file(db_conn, source_file, config, source_name, run_id)
    
    # 2. Ingest second time
    with patch('archivist.db.add_file_record') as mock_add:
        success = ingestor.ingest_file(db_conn, source_file, config, source_name, run_id)
        assert success is True
        # add_file_record should NOT be called again
        mock_add.assert_not_called()

def test_ingest_filename_collision(db_conn, repo_root, source_dir, config):
    """Test filename collision handling (different content, same destination path)."""
    # Arrange
    # Both files named 'collision.txt' but different content
    # They should end up in the same destination directory if they have the same type and year
    dir1 = source_dir / "dir1"
    dir1.mkdir()
    file1 = dir1 / "collision.txt"
    file1.write_text("content 1")
    
    dir2 = source_dir / "dir2"
    dir2.mkdir()
    file2 = dir2 / "collision.txt"
    file2.write_text("content 2")
    
    # Mock mtime so they go to the same year
    now = datetime.datetime.now().timestamp()
    os.utime(file1, (now, now))
    os.utime(file2, (now, now))
    
    source_name = "test_source"
    run_id = 1
    
    # 1. Ingest first file
    ingestor.ingest_file(db_conn, file1, config, source_name, run_id)
    
    # 2. Ingest second file (same name, different content)
    success = ingestor.ingest_file(db_conn, file2, config, source_name, run_id)
    
    # Assert
    assert success is True
    
    # Verify both exist in DB
    record1 = db.get_file_by_hash(db_conn, hasher.compute_sha256(file1))
    record2 = db.get_file_by_hash(db_conn, hasher.compute_sha256(file2))
    
    assert record1 is not None
    assert record2 is not None
    assert record1["repo_path"] != record2["repo_path"]
    assert record1["repo_path"].endswith("collision.txt")
    assert record2["repo_path"].endswith("collision_1.txt") or record2["repo_path"].endswith("collision.txt.01")
    
    # Verify both exist in repo
    assert (repo_root / record1["repo_path"]).exists()
    assert (repo_root / record2["repo_path"]).exists()
    assert (repo_root / record2["repo_path"]).read_text() == "content 2"

def test_ingest_verification_failure_cleanup(db_conn, repo_root, source_dir, config):
    """Test atomic cleanup on verification failure (hash mismatch after copy)."""
    # Arrange
    source_file = source_dir / "test.txt"
    source_file.write_text("original content")
    source_name = "test_source"
    run_id = 1
    
    # Mock compute_sha256 to return different hash for destination
    original_compute = hasher.compute_sha256
    def side_effect(path, **kwargs):
        # If path is in repo_root, it's the destination file
        if str(repo_root) in str(Path(path).absolute()):
            return "mismatch-hash"
        return original_compute(path, **kwargs)
    
    # Act
    with patch('archivist.hasher.compute_sha256', side_effect=side_effect):
        success = ingestor.ingest_file(db_conn, source_file, config, source_name, run_id)
    
    # Assert
    assert success is False
    
    # Verify no record in DB
    source_hash = original_compute(source_file)
    assert db.get_file_by_hash(db_conn, source_hash) is None
    
    # Verify no file in repo (cleaned up)
    repo_files = [f for f in repo_root.glob("**/*") if f.is_file()]
    assert len(repo_files) == 0

def test_ingest_db_failure_cleanup(db_conn, repo_root, source_dir, config):
    """Test atomic cleanup on database recording failure."""
    # Arrange
    source_file = source_dir / "test.txt"
    source_file.write_text("hello world")
    source_name = "test_source"
    run_id = 1
    
    # Act
    with patch('archivist.db.add_file_record', side_effect=Exception("DB Error")):
        success = ingestor.ingest_file(db_conn, source_file, config, source_name, run_id)
    
    # Assert
    assert success is False
    
    # Verify no file in repo (cleaned up)
    repo_files = [f for f in repo_root.glob("**/*") if f.is_file()]
    assert len(repo_files) == 0

def test_ingest_repo_path_classification(db_conn, repo_root, source_dir, config):
    """Test correct repo path classification based on extension and date."""
    # Arrange
    source_file = source_dir / "photo.jpg"
    source_file.write_text("pretend image")
    
    # Use fixed year for predictability
    # 1200000000 is Thu Jan 10 2008 21:20:00 UTC
    mtime = 1200000000.0
    os.utime(source_file, (mtime, mtime))
    
    source_name = "camera"
    run_id = 1
    
    # Act
    success = ingestor.ingest_file(db_conn, source_file, config, source_name, run_id)
    
    # Assert
    assert success is True
    record = db.get_file_by_hash(db_conn, hasher.compute_sha256(source_file))
    # classifier.py: default layout is type_year -> Category/Year/
    # photo.jpg -> Images category. Year 2008.
    assert record["repo_path"].startswith("Images/2008/")
    assert record["repo_path"].endswith("photo.jpg")

def test_ingest_preserve_layout_jpeg(db_conn, repo_root, source_dir):
    """Test preserve layout: JPEGs go to Category/Year."""
    config = {
        "repository": {"root": str(repo_root)},
        "ingest": {"layout": "preserve", "year_file_types": ["jpg", "jpeg"]}
    }
    source_file = source_dir / "photo.jpg"
    source_file.write_text("pretend image")
    mtime = 1200000000.0  # 2008
    os.utime(source_file, (mtime, mtime))

    success = ingestor.ingest_file(db_conn, source_file, config, "photos", 1, relative_path="vacation/photo.jpg")
    assert success is True
    record = db.get_file_by_hash(db_conn, hasher.compute_sha256(source_file))
    assert record["repo_path"].startswith("Images/2008/")
    assert record["source_relative_path"] == "vacation/photo.jpg"

def test_ingest_preserve_layout_non_jpeg(db_conn, repo_root, source_dir):
    """Test preserve layout: non-JPEG preserves relative path structure."""
    config = {
        "repository": {"root": str(repo_root)},
        "ingest": {"layout": "preserve", "year_file_types": ["jpg", "jpeg"]}
    }
    source_file = source_dir / "main.py"
    subdir = source_dir / "my-app" / "src"
    subdir.mkdir(parents=True)
    source_file = subdir / "main.py"
    source_file.write_text("print('hello')")

    success = ingestor.ingest_file(db_conn, source_file, config, "projects", 1, relative_path="my-app/src/main.py")
    assert success is True
    record = db.get_file_by_hash(db_conn, hasher.compute_sha256(source_file))
    assert record["repo_path"] == str(Path("my-app/src/main.py"))

def test_ingest_preserve_collision_newer_wins(db_conn, repo_root, source_dir):
    """Test preserve layout collision: newer mtime gets canonical path, older gets suffix."""
    config = {
        "repository": {"root": str(repo_root)},
        "ingest": {"layout": "preserve", "year_file_types": ["jpg", "jpeg"]}
    }
    # Create two files with same name but in different source dirs,
    # both mapping to the same relative path "project/config.yml"
    dir_old = source_dir / "v1"
    dir_old.mkdir()
    file_old = dir_old / "config.yml"
    file_old.write_text("version: 1")
    old_mtime = 1700000000.0  # 2023
    os.utime(file_old, (old_mtime, old_mtime))

    dir_new = source_dir / "v2"
    dir_new.mkdir()
    file_new = dir_new / "config.yml"
    file_new.write_text("version: 2")
    new_mtime = 1800000000.0  # 2027
    os.utime(file_new, (new_mtime, new_mtime))

    source_name = "project_source"
    run_id = 1

    # Ingest older file first with preserve layout
    success1 = ingestor.ingest_file(db_conn, file_old, config, source_name, run_id, relative_path="project/config.yml")
    assert success1 is True

    # Ingest newer file with same relative path — should replace the old one
    success2 = ingestor.ingest_file(db_conn, file_new, config, source_name, run_id, relative_path="project/config.yml")
    assert success2 is True

    # The newer file should be at canonical path, older file at .01 suffix
    record_old = db.get_file_by_hash(db_conn, hasher.compute_sha256(file_old))
    record_new = db.get_file_by_hash(db_conn, hasher.compute_sha256(file_new))

    assert record_old is not None
    assert record_new is not None
    # Newer file should be at the canonical path
    assert record_new["repo_path"] == str(Path("project/config.yml"))
    # Older file should have been moved to .01 suffix
    assert ".01" in record_old["repo_path"]
