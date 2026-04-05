import hashlib
import pytest
from pathlib import Path
from archivist.hasher import compute_sha256

def test_compute_sha256_small_file(tmp_path):
    """Test hashing a small file (less than chunk size)."""
    file_content = b"Hello, World!"
    file_path = tmp_path / "small_file.txt"
    file_path.write_bytes(file_content)
    
    expected_hash = hashlib.sha256(file_content).hexdigest()
    actual_hash = compute_sha256(file_path)
    
    assert actual_hash == expected_hash

def test_compute_sha256_large_file(tmp_path):
    """Test hashing a larger file (more than chunk size) to verify streaming."""
    # chunk_size defaults to 65536. Let's create a 128KB + some bytes file.
    chunk_size = 65536
    file_content = b"a" * (chunk_size * 2 + 100)
    file_path = tmp_path / "large_file.bin"
    file_path.write_bytes(file_content)
    
    expected_hash = hashlib.sha256(file_content).hexdigest()
    actual_hash = compute_sha256(file_path, chunk_size=chunk_size)
    
    assert actual_hash == expected_hash

def test_compute_sha256_empty_file(tmp_path):
    """Test hashing an empty file."""
    file_path = tmp_path / "empty_file.txt"
    file_path.touch()
    
    expected_hash = hashlib.sha256(b"").hexdigest()
    actual_hash = compute_sha256(file_path)
    
    assert actual_hash == expected_hash

def test_compute_sha256_file_not_found():
    """Test that FileNotFoundError is raised for missing files."""
    with pytest.raises(FileNotFoundError):
        compute_sha256(Path("/nonexistent/file/path/that/really/should/not/exist/at/all"))

def test_compute_sha256_custom_chunk_size(tmp_path):
    """Test hashing with a non-default chunk size."""
    file_content = b"Testing custom chunk size hashing."
    file_path = tmp_path / "custom_chunk.txt"
    file_path.write_bytes(file_content)
    
    expected_hash = hashlib.sha256(file_content).hexdigest()
    # Use a very small chunk size to force multiple updates
    actual_hash = compute_sha256(file_path, chunk_size=4)
    
    assert actual_hash == expected_hash

def test_compute_sha256_permission_denied(tmp_path):
    """Test handling of permission errors."""
    file_path = tmp_path / "no_access.txt"
    file_path.write_bytes(b"secret")
    file_path.chmod(0o000)
    
    try:
        with pytest.raises(PermissionError):
            compute_sha256(file_path)
    finally:
        # Restore permissions so tmp_path can clean up
        file_path.chmod(0o644)
