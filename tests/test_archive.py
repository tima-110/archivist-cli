import pytest
import zipfile
import tarfile
import os
import tempfile
from pathlib import Path
from archivist.sources.archive import ArchiveSource, ArchiveFileHandle

@pytest.fixture
def temp_archives(tmp_path):
    # Create a ZIP archive
    zip_path = tmp_path / "test.zip"
    with zipfile.ZipFile(zip_path, 'w') as z:
        z.writestr("file1.txt", "content1")
        z.writestr("subdir/file2.txt", "content2")
    
    # Create a dummy file to add to tars
    f1_content = b"tar_content1"
    f1 = tmp_path / "f1.txt"
    f1.write_bytes(f1_content)
    
    f2_content = b"tar_content2"
    f2_dir = tmp_path / "sub"
    f2_dir.mkdir()
    f2 = f2_dir / "f2.txt"
    f2.write_bytes(f2_content)

    # Create a TAR archive
    tar_path = tmp_path / "test.tar"
    with tarfile.open(tar_path, 'w') as t:
        t.add(f1, arcname="f1.txt")
        t.add(f2, arcname="sub/f2.txt")

    # Create a TAR.GZ archive
    tgz_path = tmp_path / "test.tar.gz"
    with tarfile.open(tgz_path, 'w:gz') as t:
        t.add(f1, arcname="f1.txt")

    # Create a TAR.BZ2 archive
    tbz2_path = tmp_path / "test.tar.bz2"
    with tarfile.open(tbz2_path, 'w:bz2') as t:
        t.add(f1, arcname="f1.txt")

    return {
        "zip": zip_path,
        "tar": tar_path,
        "tgz": tgz_path,
        "tbz2": tbz2_path,
        "root": tmp_path
    }

def test_archive_source_test_connection(temp_archives):
    # Valid path to archive
    config = {"path": str(temp_archives["zip"])}
    source = ArchiveSource("archive", config)
    assert source.test_connection() is True

    # Valid path to directory containing archives
    config = {"path": str(temp_archives["root"])}
    source = ArchiveSource("archive", config)
    assert source.test_connection() is True

    # Invalid path
    config = {"path": str(temp_archives["root"] / "nonexistent")}
    source = ArchiveSource("archive", config)
    assert source.test_connection() is False

    # Missing path
    source = ArchiveSource("archive", {})
    assert source.test_connection() is False

def test_archive_source_scan_zip(temp_archives):
    config = {"path": str(temp_archives["zip"])}
    source = ArchiveSource("archive", config)
    
    files = []
    # We must read while the generator is active if we want to access the extracted files,
    # because ArchiveSource cleans up the temp dir after each archive.
    for f in source.scan():
        files.append((f.name, f.read(), f.source_path))

    assert len(files) == 2
    
    f1 = next(item for item in files if item[0] == "file1.txt")
    assert f1[1] == b"content1"
    assert f1[2] == f"archive://{temp_archives['zip'].absolute()}::file1.txt"

    f2 = next(item for item in files if item[0] == "file2.txt")
    assert f2[1] == b"content2"
    assert f2[2] == f"archive://{temp_archives['zip'].absolute()}::subdir/file2.txt"

def test_archive_source_scan_tar(temp_archives):
    for fmt in ["tar", "tgz", "tbz2"]:
        config = {"path": str(temp_archives[fmt])}
        source = ArchiveSource("archive", config)
        
        files = []
        for f in source.scan():
            files.append((f.name, f.read(), f.source_path))

        expected_count = 2 if fmt == "tar" else 1
        assert len(files) == expected_count
        
        f1 = next(item for item in files if item[0] == "f1.txt")
        assert f1[1] == b"tar_content1"
        assert f1[2] == f"archive://{temp_archives[fmt].absolute()}::f1.txt"

def test_archive_source_scan_directory(temp_archives):
    # This should find all archives in the directory
    config = {"path": str(temp_archives["root"])}
    source = ArchiveSource("archive", config)
    files = list(source.scan())

    # zip(2) + tar(2) + tgz(1) + tbz2(1) = 6 files
    assert len(files) == 6

def test_archive_source_cleanup(temp_archives, monkeypatch):
    config = {"path": str(temp_archives["zip"])}
    source = ArchiveSource("archive", config)
    
    # Track created temporary directories
    created_dirs = []
    original_td = tempfile.TemporaryDirectory
    
    class MockTD(original_td):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created_dirs.append(self.name)
            
    monkeypatch.setattr(tempfile, "TemporaryDirectory", MockTD)
    
    # Run scan and consume it
    for f in source.scan():
        # While iterating, the directory should exist
        assert os.path.exists(created_dirs[0])
        
    # After iteration, the directory should be gone
    assert len(created_dirs) == 1
    assert not os.path.exists(created_dirs[0])

def test_archive_source_invalid_archive(tmp_path, caplog):
    # Create a corrupted/invalid archive
    corrupt_zip = tmp_path / "corrupt.zip"
    corrupt_zip.write_text("this is not a zip file")
    
    config = {"path": str(corrupt_zip)}
    source = ArchiveSource("archive", config)
    
    # This should log an error but not crash
    files = list(source.scan())
    assert len(files) == 0
    assert "Failed to extract archive" in caplog.text

def test_archive_file_handle_io(temp_archives):
    config = {"path": str(temp_archives["zip"])}
    source = ArchiveSource("archive", config)
    
    for f in source.scan():
        if f.name == "file1.txt":
            # Test read()
            assert f.read() == b"content1"
            # Test open()
            with f.open() as open_f:
                assert open_f.read() == b"content1"

def test_archive_source_unsupported_extension(tmp_path):
    unsupported = tmp_path / "test.rar"
    unsupported.write_text("rar content")
    
    config = {"path": str(unsupported)}
    source = ArchiveSource("archive", config)
    files = list(source.scan())
    assert len(files) == 0
