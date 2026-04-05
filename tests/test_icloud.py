import os
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock
from archivist.sources.icloud import ICloudSource

def test_icloud_source_scan_stubs(tmp_path):
    """
    Test that ICloudSource.scan() correctly detects and skips iCloud stub files
    identified by name (.filename.icloud) and zero size.
    """
    # 1. Normal file (should be yielded)
    normal_file = tmp_path / "normal.txt"
    normal_file.write_text("normal content")
    
    # 2. Zero-byte normal file (should be yielded)
    zero_byte_normal = tmp_path / "empty.txt"
    zero_byte_normal.write_text("")
    
    # 3. iCloud stub file by name (zero-byte, starts with dot, contains .icloud)
    # This should be skipped.
    icloud_stub = tmp_path / ".original.jpg.icloud"
    icloud_stub.write_text("")
    
    # 4. File with .icloud in name but HAS content (should be yielded)
    # Implementation should only skip zero-byte stubs.
    icloud_prefix_with_content = tmp_path / ".other.txt.icloud"
    icloud_prefix_with_content.write_text("not a stub")

    # 5. File that contains .icloud but doesn't start with a dot (should be yielded)
    not_a_stub_name = tmp_path / "not_a_stub.icloud"
    not_a_stub_name.write_text("")

    config = {"path": str(tmp_path)}
    source = ICloudSource("icloud", config)
    
    # Mock listxattr to be empty and present to avoid confusion
    with patch("archivist.sources.icloud.os") as mock_os:
        mock_os.path = os.path
        mock_os.listxattr.return_value = []
        
        files = list(source.scan())

    names = {f.name for f in files}
    assert "normal.txt" in names
    assert "empty.txt" in names
    assert ".other.txt.icloud" in names
    assert "not_a_stub.icloud" in names
    assert ".original.jpg.icloud" not in names
    assert len(files) == 4

def test_icloud_source_scan_xattr_stub(tmp_path):
    """
    Test that ICloudSource.scan() correctly detects and skips iCloud stub files
    identified by com.apple.icloud extended attributes.
    """
    # 1. Normal file
    normal_file = tmp_path / "normal.txt"
    normal_file.write_text("normal content")
    
    # 2. Zero-byte file with xattr (should be skipped)
    xattr_stub = tmp_path / "evicted.jpg"
    xattr_stub.write_text("")
    
    # 3. File with xattr but HAS content (should be yielded)
    # This represents a file that is downloaded but still has the attribute.
    xattr_with_content = tmp_path / "downloaded.jpg"
    xattr_with_content.write_text("actual data")

    config = {"path": str(tmp_path)}
    source = ICloudSource("icloud", config)
    
    # Setup mock for os.listxattr
    def mock_listxattr(path):
        name = Path(path).name
        if name in ["evicted.jpg", "downloaded.jpg"]:
            return ["com.apple.icloud.metadata.something"]
        return []

    with patch("archivist.sources.icloud.os") as mock_os:
        mock_os.path = os.path
        mock_os.listxattr.side_effect = mock_listxattr
        # Ensure hasattr(os, 'listxattr') returns True
        mock_os.listxattr.__name__ = "listxattr" 
        
        files = list(source.scan())

    names = {f.name for f in files}
    assert "normal.txt" in names
    assert "downloaded.jpg" in names
    assert "evicted.jpg" not in names
    assert len(files) == 2

def test_icloud_source_is_stub_logic():
    """
    Test the _is_stub logic directly with various conditions.
    """
    source = ICloudSource("icloud", {"path": "/dummy"})
    
    # Helper to create a mock FileHandle
    def create_handle(name, size):
        handle = MagicMock()
        handle.name = name
        handle.size = size
        handle.source_path = f"/path/to/{name}"
        return handle

    with patch("archivist.sources.icloud.os") as mock_os:
        mock_os.path = os.path
        
        # Case 1: .icloud prefix and zero size -> Stub
        handle = create_handle(".file.txt.icloud", 0)
        mock_os.listxattr.return_value = []
        assert source._is_stub(handle) is True
            
        # Case 2: .icloud prefix but non-zero size -> Not a stub
        handle = create_handle(".file.txt.icloud", 100)
        assert source._is_stub(handle) is False
        
        # Case 3: No .icloud prefix, zero size, has xattr -> Stub
        handle = create_handle("normal.txt", 0)
        mock_os.listxattr.return_value = ["com.apple.icloud.something"]
        assert source._is_stub(handle) is True

        # Case 4: No .icloud prefix, zero size, no xattr -> Not a stub
        handle = create_handle("normal.txt", 0)
        mock_os.listxattr.return_value = ["other.attr"]
        assert source._is_stub(handle) is False

def test_icloud_source_xattr_errors(tmp_path):
    """
    Test that ICloudSource handles errors or missing listxattr gracefully.
    """
    file1 = tmp_path / "file1.txt"
    file1.write_text("")
    
    config = {"path": str(tmp_path)}
    source = ICloudSource("icloud", config)
    
    # Case: listxattr raises OSError (e.g. not supported on filesystem)
    with patch("archivist.sources.icloud.os") as mock_os:
        mock_os.path = os.path
        mock_os.listxattr.side_effect = OSError("Not supported")
        
        files = list(source.scan())
        assert len(files) == 1
        assert files[0].name == "file1.txt"

    # Case: listxattr attribute missing from os module
    with patch("archivist.sources.icloud.os", spec=["path"]) as mock_os:
        mock_os.path = os.path
        # mock_os doesn't have listxattr
        assert not hasattr(mock_os, "listxattr")
        
        files = list(source.scan())
        assert len(files) == 1
        assert files[0].name == "file1.txt"
