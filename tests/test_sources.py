import os
import pytest
import logging
from pathlib import Path
from unittest.mock import MagicMock, patch
from archivist.sources.base import Source, FileHandle
from archivist.sources.local import LocalSource, LocalFileHandle

# Dummy implementation of Source and FileHandle for base class testing
class DummyFileHandle(FileHandle):
    def read(self, chunk_size: int = -1) -> bytes:
        return b"dummy content"

    def open(self):
        return None

class DummySource(Source):
    def scan(self):
        yield DummyFileHandle("dummy.txt", 10, 100.0, "/path/dummy.txt")
    
    def test_connection(self):
        return True

def test_base_source_initialization():
    config = {"path": "/tmp"}
    source = DummySource("test_source", config)
    assert source.name == "test_source"
    assert source.config == config

def test_base_file_handle_initialization():
    handle = DummyFileHandle("test.txt", 100, 1234567.89, "/tmp/test.txt")
    assert handle.name == "test.txt"
    assert handle.size == 100
    assert handle.mtime == 1234567.89
    assert handle.source_path == "/tmp/test.txt"
    assert handle.relative_path == ""

def test_base_file_handle_relative_path():
    handle = DummyFileHandle("test.txt", 100, 1234567.89, "/tmp/test.txt", relative_path="project/test.txt")
    assert handle.relative_path == "project/test.txt"

def test_base_source_delete_raises_not_implemented():
    source = DummySource("test", {})
    handle = DummyFileHandle("test.txt", 0, 0, "/tmp/test.txt")
    with pytest.raises(NotImplementedError):
        source.delete(handle)

# LocalSource Tests
def test_local_source_test_connection(tmp_path):
    # Case: existing directory
    config = {"path": str(tmp_path)}
    source = LocalSource("local", config)
    assert source.test_connection() is True

    # Case: non-existing directory
    config = {"path": str(tmp_path / "missing")}
    source = LocalSource("local", config)
    assert source.test_connection() is False

    # Case: no path in config
    source = LocalSource("local", {})
    assert source.test_connection() is False

def test_local_source_scan_basic(tmp_path):
    # Create some files
    file1 = tmp_path / "file1.txt"
    file1.write_text("content1")
    subdir = tmp_path / "subdir"
    subdir.mkdir()
    file2 = subdir / "file2.txt"
    file2.write_text("content2")

    config = {"path": str(tmp_path)}
    source = LocalSource("local", config)
    files = list(source.scan())

    assert len(files) == 2
    names = {f.name for f in files}
    assert names == {"file1.txt", "file2.txt"}
    
    # Verify metadata
    f1 = next(f for f in files if f.name == "file1.txt")
    assert f1.size == 8
    assert f1.mtime > 0
    assert f1.source_path == str(file1.absolute())
    assert f1.relative_path == "file1.txt"

    f2 = next(f for f in files if f.name == "file2.txt")
    assert f2.relative_path == str(Path("subdir/file2.txt"))

def test_local_source_scan_exclusions(tmp_path):
    # Create files
    (tmp_path / "keep.txt").write_text("keep")
    (tmp_path / "skip.tmp").write_text("skip")
    (tmp_path / ".DS_Store").write_text("trash")
    subdir = tmp_path / "node_modules"
    subdir.mkdir()
    (subdir / "skip_me.js").write_text("skipped")

    config = {
        "path": str(tmp_path),
        "exclusions": {
            "patterns": ["*.tmp", ".DS_Store", "node_modules/*"]
        }
    }
    source = LocalSource("local", config)
    files = list(source.scan())

    assert len(files) == 1
    assert files[0].name == "keep.txt"

def test_local_source_scan_symlinks(tmp_path):
    # File structure:
    # tmp_path/
    #   real_file.txt
    #   link_to_file -> real_file.txt
    #   real_dir/
    #     inner_file.txt
    #   link_to_dir -> real_dir/
    
    real_file = tmp_path / "real_file.txt"
    real_file.write_text("real")
    
    link_to_file = tmp_path / "link_to_file"
    link_to_file.symlink_to(real_file)
    
    real_dir = tmp_path / "real_dir"
    real_dir.mkdir()
    inner_file = real_dir / "inner_file.txt"
    inner_file.write_text("inner")
    
    link_to_dir = tmp_path / "link_to_dir"
    link_to_dir.symlink_to(real_dir)

    config = {"path": str(tmp_path)}
    source = LocalSource("local", config)
    files = list(source.scan())

    names = [f.name for f in files]
    assert "real_file.txt" in names
    assert "link_to_file" in names
    # inner_file.txt should be found once (via real_dir)
    # the symlink link_to_dir is followed but its target real_dir is already visited
    assert names.count("inner_file.txt") == 1
    
    # Verify we got absolute paths for source_path
    for f in files:
        assert os.path.isabs(f.source_path)

def test_local_source_scan_external_symlink(tmp_path):
    # base_path/
    #   link_to_external -> external_dir/
    # external_dir/
    #   external_file.txt
    
    base_path = tmp_path / "base"
    base_path.mkdir()
    
    external_dir = tmp_path / "external"
    external_dir.mkdir()
    external_file = external_dir / "external_file.txt"
    external_file.write_text("external")
    
    link_to_external = base_path / "link_to_external"
    link_to_external.symlink_to(external_dir)
    
    config = {"path": str(base_path)}
    source = LocalSource("local", config)
    files = list(source.scan())
    
    names = [f.name for f in files]
    assert "external_file.txt" in names

def test_local_source_scan_cycle(tmp_path):
    # Create a cycle:
    # tmp_path/
    #   subdir/
    #     cycle_link -> ../
    
    subdir = tmp_path / "subdir"
    subdir.mkdir()
    cycle_link = subdir / "cycle_link"
    cycle_link.symlink_to(tmp_path)
    
    (tmp_path / "top_file.txt").write_text("top")

    config = {"path": str(tmp_path)}
    source = LocalSource("local", config)
    
    # This should not infinite loop
    files = list(source.scan())
    
    names = [f.name for f in files]
    assert "top_file.txt" in names
    # The visited_real_paths should prevent it from re-scanning tmp_path via cycle_link

def test_local_source_scan_permission_error(tmp_path, caplog):
    restricted_dir = tmp_path / "restricted"
    restricted_dir.mkdir()
    (restricted_dir / "secret.txt").write_text("secret")
    
    config = {"path": str(tmp_path)}
    source = LocalSource("local", config)

    # Simulate PermissionError during scan
    with patch.object(Path, "rglob", side_effect=PermissionError):
        files = list(source.scan())
        assert len(files) == 0
        assert "Permission denied" in caplog.text

def test_local_file_handle_io(tmp_path):
    p = tmp_path / "test.txt"
    p.write_bytes(b"hello world")
    
    handle = LocalFileHandle(p, str(p.absolute()))
    
    # Test read()
    assert handle.read() == b"hello world"
    assert handle.read(5) == b"hello"
    
    # Test open()
    with handle.open() as f:
        assert f.read() == b"hello world"

def test_local_file_handle_file_not_found(tmp_path):
    p = tmp_path / "missing.txt"
    # Don't create the file
    handle = LocalFileHandle(p, str(p.absolute()))
    with pytest.raises(FileNotFoundError):
        handle.read()

def test_local_source_delete(tmp_path):
    p = tmp_path / "to_delete.txt"
    p.write_text("gone")
    
    handle = LocalFileHandle(p, str(p.absolute()))
    source = LocalSource("local", {"path": str(tmp_path)})
    
    assert p.exists()
    source.delete(handle)
    assert not p.exists()

def test_local_source_scan_invalid_path(caplog):
    source = LocalSource("local", {"path": "/non/existent/path/for/sure/12345"})
    files = list(source.scan())
    assert len(files) == 0
    assert "not a directory" in caplog.text

def test_local_source_scan_missing_path(caplog):
    source = LocalSource("local", {})
    files = list(source.scan())
    assert len(files) == 0
    assert "missing 'path' configuration" in caplog.text

def test_local_file_handle_permission_error_metadata(tmp_path):
    p = tmp_path / "denied.txt"
    p.write_text("content")
    
    # Simulate PermissionError when calling stat()
    with patch.object(Path, "stat", side_effect=PermissionError):
        handle = LocalFileHandle(p, str(p.absolute()))
        assert handle.size == 0
        assert handle.mtime == 0
