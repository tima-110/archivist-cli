import pytest
from unittest.mock import MagicMock, patch, call
import ftplib
import socket
import io
from datetime import datetime, timezone
from archivist.sources.ftp import FTPSource, FTPFileHandle, FTPStreamingReader

@pytest.fixture
def ftp_config():
    return {
        "host": "ftp.example.com",
        "port": 21,
        "user": "testuser",
        "remote_path": "/test/path",
        "secrets": {
            "ftp_secret": "testpass"
        },
        "secrets_key": "ftp_secret"
    }

@pytest.fixture
def mock_ftp():
    with patch("ftplib.FTP") as mock:
        ftp_instance = mock.return_value
        yield ftp_instance

@pytest.fixture
def mock_ftp_tls():
    with patch("ftplib.FTP_TLS") as mock:
        ftp_instance = mock.return_value
        yield ftp_instance

def test_ftpsource_init(ftp_config):
    source = FTPSource("test_ftp", ftp_config)
    assert source.name == "test_ftp"
    assert source.host == "ftp.example.com"
    assert source.port == 21
    assert source.user == "testuser"
    assert source.password == "testpass"
    assert source.remote_path == "/test/path"

def test_ftpsource_test_connection_success(ftp_config, mock_ftp):
    source = FTPSource("test_ftp", ftp_config)
    assert source.test_connection() is True
    mock_ftp.connect.assert_called_with("ftp.example.com", 21, timeout=30)
    mock_ftp.login.assert_called_with("testuser", "testpass")
    mock_ftp.quit.assert_called_once()

def test_ftpsource_test_connection_failure(ftp_config, mock_ftp):
    source = FTPSource("test_ftp", ftp_config)
    mock_ftp.connect.side_effect = socket.error("Connection refused")
    assert source.test_connection() is False

def test_ftpsource_scan_mlsd(ftp_config, mock_ftp):
    source = FTPSource("test_ftp", ftp_config)
    
    # Mock MLSD output
    mock_ftp.mlsd.return_value = [
        ("file1.txt", {"type": "file", "size": "100", "modify": "20230101120000"}),
        ("subdir", {"type": "dir"}),
        (".", {"type": "dir"}),
        ("..", {"type": "dir"}),
    ]
    
    # Mock second call for recursion
    def side_effect(path):
        if path == "/test/path":
            return [
                ("file1.txt", {"type": "file", "size": "100", "modify": "20230101120000"}),
                ("subdir", {"type": "dir"}),
            ]
        elif path == "/test/path/subdir":
            return [
                ("file2.txt", {"type": "file", "size": "200", "modify": "20230101130000"}),
            ]
        return []
    
    mock_ftp.mlsd.side_effect = side_effect
    
    files = list(source.scan())
    
    assert len(files) == 2
    assert files[0].name == "file1.txt"
    assert files[0].size == 100
    assert files[0].source_path == "/test/path/file1.txt"
    # 2023-01-01 12:00:00 UTC
    expected_mtime = datetime(2023, 1, 1, 12, 0, 0, tzinfo=timezone.utc).timestamp()
    assert files[0].mtime == expected_mtime
    
    assert files[1].name == "file2.txt"
    assert files[1].size == 200
    assert files[1].source_path == "/test/path/subdir/file2.txt"

def test_ftpsource_scan_mlsd_fallback_list(ftp_config, mock_ftp):
    source = FTPSource("test_ftp", ftp_config)
    
    # MLSD raises error
    mock_ftp.mlsd.side_effect = ftplib.error_perm("500 MLSD not understood")
    
    # Mock LIST output via retrlines
    def mock_retrlines(cmd, callback):
        if cmd == "LIST /test/path":
            callback("-rw-r--r--    1 user     group     100 Jan  1 12:34 file1.txt")
            callback("drwxr-xr-x    2 user     group    4096 Jan  1 12:34 subdir")
        elif cmd == "LIST /test/path/subdir":
            callback("-rw-r--r--    1 user     group     200 Jan  1 12:34 file2.txt")

    mock_ftp.retrlines.side_effect = mock_retrlines
    
    files = list(source.scan())
    
    assert len(files) == 2
    assert files[0].name == "file1.txt"
    assert files[0].size == 100
    assert files[1].name == "file2.txt"
    assert files[1].size == 200

def test_ftpsource_open_file(ftp_config, mock_ftp):
    source = FTPSource("test_ftp", ftp_config)
    
    mock_sock = MagicMock()
    mock_sock.makefile.return_value = io.BytesIO(b"file content")
    mock_ftp.ntransfercmd.return_value = (mock_sock, 12)
    
    with source._open_file("/test/path/file1.txt") as f:
        content = f.read()
        assert content == b"file content"
    
    mock_ftp.ntransfercmd.assert_called_with("RETR /test/path/file1.txt")
    mock_ftp.voidresp.assert_called_once()
    mock_ftp.quit.assert_called_once()

def test_ftp_file_handle_read(ftp_config, mock_ftp):
    source = FTPSource("test_ftp", ftp_config)
    handle = FTPFileHandle("file1.txt", 100, 0.0, "/test/path/file1.txt", source)
    
    mock_sock = MagicMock()
    mock_sock.makefile.return_value = io.BytesIO(b"file content")
    mock_ftp.ntransfercmd.return_value = (mock_sock, 12)
    
    content = handle.read()
    assert content == b"file content"

def test_ftpsource_retry_logic(ftp_config):
    source = FTPSource("test_ftp", ftp_config)
    
    # Patch time.sleep to speed up tests
    with patch("time.sleep"):
        # Test _retry_operation directly
        mock_op = MagicMock()
        mock_op.side_effect = [ftplib.Error("Fail 1"), socket.error("Fail 2"), "Success"]
        
        result = source._retry_operation(mock_op, "arg1", attempts=3, backoff=0.1)
        assert result == "Success"
        assert mock_op.call_count == 3
        
        # Verify it raises the last error if all attempts fail
        mock_op.side_effect = [ftplib.Error("Fail A"), socket.error("Fail B"), IOError("Fail C")]
        with pytest.raises(IOError, match="Fail C"):
            source._retry_operation(mock_op, attempts=3, backoff=0.1)

def test_ftpsource_scan_retry_on_connection(ftp_config, mock_ftp):
    source = FTPSource("test_ftp", ftp_config)
    
    # First call to _get_connection fails, second succeeds
    # Actually, we need to mock _get_connection on the source instance or the module's FTPSource
    with patch.object(FTPSource, '_get_connection') as mock_get_conn:
        mock_get_conn.side_effect = [ftplib.Error("Conn Fail"), mock_ftp]
        mock_ftp.mlsd.return_value = []
        
        # Patch time.sleep
        with patch("time.sleep"):
            list(source.scan())
            
        assert mock_get_conn.call_count == 2
        mock_ftp.quit.assert_called_once()

def test_ftpsource_tls(ftp_config, mock_ftp_tls):
    config = ftp_config.copy()
    config["use_tls"] = True
    source = FTPSource("test_ftp", config)
    
    ftp = source._get_connection()
    assert ftp == mock_ftp_tls
    mock_ftp_tls.prot_p.assert_called_once()

def test_ftp_streaming_reader_close(mock_ftp):
    mock_sock = MagicMock()
    mock_file = MagicMock()
    mock_sock.makefile.return_value = mock_file
    
    reader = FTPStreamingReader(mock_sock, mock_ftp)
    reader.close()
    
    mock_file.close.assert_called_once()
    mock_sock.close.assert_called_once()
    mock_ftp.voidresp.assert_called_once()
    mock_ftp.quit.assert_called_once()
