import sys
from unittest.mock import MagicMock

# Create mocks for the dropbox module and its submodules
mock_dropbox = MagicMock()
mock_exceptions = MagicMock()
mock_files = MagicMock()

# Define mock exception classes before the import
class MockApiError(Exception):
    def __init__(self, status_code=None):
        self.status_code = status_code
        super().__init__(f"API Error {status_code}")

class MockNetworkError(Exception):
    pass

class MockRateLimitError(Exception):
    def __init__(self, retry_after=1.0):
        self.retry_after = retry_after
        super().__init__(f"Rate limit, retry after {retry_after}")

class MockAuthError(Exception):
    pass

# Define mock metadata classes
class MockFileMetadata:
    def __init__(self, name, size, path_lower, client_modified):
        self.name = name
        self.size = size
        self.path_lower = path_lower
        self.client_modified = client_modified

class MockFolderMetadata:
    pass

# Set up the mock module structure
mock_exceptions.ApiError = MockApiError
mock_exceptions.NetworkError = MockNetworkError
mock_exceptions.RateLimitError = MockRateLimitError
mock_exceptions.AuthError = MockAuthError
mock_dropbox.exceptions = mock_exceptions

mock_files.FileMetadata = MockFileMetadata
mock_files.FolderMetadata = MockFolderMetadata
mock_dropbox.files = mock_files

# Inject the mocks into sys.modules
sys.modules["dropbox"] = mock_dropbox
sys.modules["dropbox.exceptions"] = mock_exceptions
sys.modules["dropbox.files"] = mock_files

# Now import the code under test
import pytest
import io
import time
from datetime import datetime, timezone
from unittest.mock import patch, call
from archivist.sources.dropbox import DropboxSource, DropboxFileHandle, DropboxStreamingReader

@pytest.fixture
def dropbox_config():
    return {
        "path": "/test/path",
        "secrets": {
            "dbx_secret": "test_token"
        },
        "secrets_key": "dbx_secret"
    }

@pytest.fixture
def mock_client():
    # Reset mock_dropbox for each test
    mock_dropbox.Dropbox.reset_mock()
    client = MagicMock()
    mock_dropbox.Dropbox.return_value = client
    return client

def test_dropbox_source_init(dropbox_config):
    source = DropboxSource("test_dbx", dropbox_config)
    assert source.name == "test_dbx"
    assert source.root_path == "/test/path"
    assert source.access_token == "test_token"

def test_dropbox_source_path_handling():
    # Root path
    source = DropboxSource("dbx", {"path": "/"})
    assert source.root_path == ""
    
    # Path without leading slash
    source = DropboxSource("dbx", {"path": "folder/sub"})
    assert source.root_path == "/folder/sub"

def test_dropbox_source_client_lazy_init(dropbox_config):
    source = DropboxSource("test_dbx", dropbox_config)
    assert source._client is None
    
    # Mock return value for Dropbox constructor
    client = MagicMock()
    mock_dropbox.Dropbox.return_value = client
    
    actual_client = source.client
    assert actual_client == client
    mock_dropbox.Dropbox.assert_called_with("test_token")
    assert source._client == client

def test_dropbox_source_test_connection_success(dropbox_config, mock_client):
    source = DropboxSource("test_dbx", dropbox_config)
    assert source.test_connection() is True
    mock_client.users_get_current_account.assert_called_once()

def test_dropbox_source_test_connection_failure(dropbox_config, mock_client):
    source = DropboxSource("test_dbx", dropbox_config)
    mock_client.users_get_current_account.side_effect = Exception("Auth failed")
    assert source.test_connection() is False

def test_dropbox_source_scan(dropbox_config, mock_client):
    source = DropboxSource("test_dbx", dropbox_config)
    
    # Mock entries
    file1 = MockFileMetadata(
        name="file1.txt",
        size=100,
        path_lower="/test/path/file1.txt",
        client_modified=datetime(2023, 1, 1, 12, 0, 0)
    )
    
    file2 = MockFileMetadata(
        name="file2.txt",
        size=200,
        path_lower="/test/path/subdir/file2.txt",
        client_modified=datetime(2023, 1, 1, 13, 0, 0)
    )
    
    folder1 = MockFolderMetadata()

    # Mock list_folder results
    result1 = MagicMock()
    result1.entries = [file1, folder1]
    result1.has_more = True
    result1.cursor = "cursor123"
    
    result2 = MagicMock()
    result2.entries = [file2]
    result2.has_more = False
    
    mock_client.files_list_folder.return_value = result1
    mock_client.files_list_folder_continue.return_value = result2
    
    files = list(source.scan())
    
    assert len(files) == 2
    mock_client.files_list_folder.assert_called_with("/test/path", recursive=True)
    mock_client.files_list_folder_continue.assert_called_with("cursor123")
    
    assert files[0].name == "file1.txt"
    assert files[0].size == 100
    assert files[0].source_path == "/test/path/file1.txt"
    # mtime should be in UTC
    expected_mtime1 = datetime(2023, 1, 1, 12, 0, 0, tzinfo=timezone.utc).timestamp()
    assert files[0].mtime == expected_mtime1
    
    assert files[1].name == "file2.txt"
    assert files[1].size == 200
    assert files[1].source_path == "/test/path/subdir/file2.txt"
    expected_mtime2 = datetime(2023, 1, 1, 13, 0, 0, tzinfo=timezone.utc).timestamp()
    assert files[1].mtime == expected_mtime2

def test_dropbox_source_retry_logic(dropbox_config, mock_client):
    source = DropboxSource("test_dbx", dropbox_config)
    
    mock_op = MagicMock()
    mock_op.side_effect = [MockNetworkError("fail"), MockRateLimitError(0.5), "success"]
    
    with patch("time.sleep") as mock_sleep:
        result = source._retry_operation(mock_op, attempts=3, backoff=2.0)
        assert result == "success"
        assert mock_op.call_count == 3
        assert mock_sleep.call_count == 2
        # First retry uses backoff**0 = 1.0, second uses retry_after = 0.5
        mock_sleep.assert_has_calls([call(1.0), call(0.5)])

def test_dropbox_source_retry_server_error(dropbox_config, mock_client):
    source = DropboxSource("test_dbx", dropbox_config)
    
    mock_op = MagicMock()
    mock_op.side_effect = [MockApiError(500), MockApiError(503), "success"]
    
    with patch("time.sleep") as mock_sleep:
        result = source._retry_operation(mock_op, attempts=3, backoff=0.1)
        assert result == "success"
        assert mock_op.call_count == 3
        assert mock_sleep.call_count == 2

def test_dropbox_source_permanent_api_error(dropbox_config, mock_client):
    source = DropboxSource("test_dbx", dropbox_config)
    
    mock_op = MagicMock()
    mock_op.side_effect = MockApiError(400) # Client error, should not retry
    
    with patch("time.sleep") as mock_sleep:
        with pytest.raises(MockApiError):
            source._retry_operation(mock_op, attempts=3)
        assert mock_op.call_count == 1
        assert mock_sleep.call_count == 0

def test_dropbox_source_open_file(dropbox_config, mock_client):
    source = DropboxSource("test_dbx", dropbox_config)
    
    mock_response = MagicMock()
    mock_response.raw.read.return_value = b"file content"
    mock_client.files_download.return_value = (None, mock_response)
    
    with source._open_file("/test/file.txt") as f:
        content = f.read()
        assert content == b"file content"
    
    mock_client.files_download.assert_called_with("/test/file.txt")
    mock_response.close.assert_called_once()

def test_dropbox_file_handle_read(dropbox_config, mock_client):
    source = DropboxSource("test_dbx", dropbox_config)
    handle = DropboxFileHandle("file.txt", 10, 0.0, "/test/file.txt", source)
    
    mock_response = MagicMock()
    mock_response.raw.read.return_value = b"hello world"
    mock_client.files_download.return_value = (None, mock_response)
    
    # Test read() which calls open()
    assert handle.read() == b"hello world"
    mock_client.files_download.assert_called_with("/test/file.txt")

def test_dropbox_streaming_reader_read():
    mock_response = MagicMock()
    mock_response.raw.read.return_value = b"some data"
    reader = DropboxStreamingReader(mock_response)
    
    assert reader.read(5) == b"some data"
    mock_response.raw.read.assert_called_with(5)

def test_dropbox_streaming_reader_close():
    mock_response = MagicMock()
    reader = DropboxStreamingReader(mock_response)
    reader.close()
    mock_response.close.assert_called_once()

def test_dropbox_source_scan_auth_error(dropbox_config, mock_client, caplog):
    source = DropboxSource("test_dbx", dropbox_config)
    mock_client.files_list_folder.side_effect = MockAuthError("Auth failed")
    
    files = list(source.scan())
    assert len(files) == 0
    assert "Authentication failed" in caplog.text

def test_dropbox_source_delete(dropbox_config, mock_client):
    source = DropboxSource("test_dbx", dropbox_config)
    handle = DropboxFileHandle("file.txt", 10, 0.0, "/test/file.txt", source)
    
    source.delete(handle)
    mock_client.files_delete_v2.assert_called_with("/test/file.txt")
