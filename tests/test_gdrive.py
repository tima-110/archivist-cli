import sys
from unittest.mock import MagicMock, patch, call

# Create mocks for google related modules
mock_google = MagicMock()
mock_google_auth = MagicMock()
mock_google_auth_transport = MagicMock()
mock_google_auth_transport_requests = MagicMock()
mock_google_oauth2 = MagicMock()
mock_google_oauth2_credentials = MagicMock()
mock_google_auth_oauthlib = MagicMock()
mock_google_auth_oauthlib_flow = MagicMock()
mock_googleapiclient = MagicMock()
mock_googleapiclient_discovery = MagicMock()
mock_googleapiclient_http = MagicMock()
mock_googleapiclient_errors = MagicMock()
mock_requests = MagicMock()

# Define mock HttpError
class MockResp:
    def __init__(self, status):
        self.status = status
        self.reason = "Error"

class MockHttpError(Exception):
    def __init__(self, status, content=b'Error'):
        self.resp = MockResp(status)
        self.content = content
        super().__init__(f"HTTP Error {status}")

mock_googleapiclient_errors.HttpError = MockHttpError

# Inject mocks into sys.modules
sys.modules["requests"] = mock_requests
sys.modules["google"] = mock_google
sys.modules["google.auth"] = mock_google_auth
sys.modules["google.auth.transport"] = mock_google_auth_transport
sys.modules["google.auth.transport.requests"] = mock_google_auth_transport_requests
sys.modules["google.oauth2"] = mock_google_oauth2
sys.modules["google.oauth2.credentials"] = mock_google_oauth2_credentials
sys.modules["google_auth_oauthlib"] = mock_google_auth_oauthlib
sys.modules["google_auth_oauthlib.flow"] = mock_google_auth_oauthlib_flow
sys.modules["googleapiclient"] = mock_googleapiclient
sys.modules["googleapiclient.discovery"] = mock_googleapiclient_discovery
sys.modules["googleapiclient.http"] = mock_googleapiclient_http
sys.modules["googleapiclient.errors"] = mock_googleapiclient_errors

# Now import the code under test
import pytest
import io
import time
import json
import os
from datetime import datetime, timezone
from archivist.sources.gdrive import GDriveSource, GDriveFileHandle, GDriveStreamingReader

@pytest.fixture(autouse=True)
def reset_global_mocks():
    mock_requests.reset_mock()
    mock_requests.get.reset_mock()
    mock_requests.get.side_effect = None
    mock_requests.get.return_value = MagicMock()
    mock_googleapiclient_discovery.build.reset_mock()

@pytest.fixture
def gdrive_config():
    return {
        "name": "test_gdrive",
        "path": "/test/path",
        "credentials_file": "/tmp/credentials.json",
        "token_file": "/tmp/token.json"
    }

@pytest.fixture
def mock_creds():
    creds = MagicMock()
    creds.valid = True
    creds.expired = False
    creds.token = "test_token"
    creds.to_json.return_value = '{"token": "test_token"}'
    return creds

@pytest.fixture
def mock_service():
    service = MagicMock()
    mock_googleapiclient_discovery.build.return_value = service
    return service

def test_gdrive_source_init(gdrive_config):
    source = GDriveSource("test_gdrive", gdrive_config)
    assert source.name == "test_gdrive"
    assert source.root_path == "/test/path"
    assert source.credentials_file == "/tmp/credentials.json"
    assert source.token_file == "/tmp/token.json"

def test_gdrive_source_init_secrets():
    config = {
        "secrets_key": "gdrive_auth",
        "secrets": {
            "gdrive_auth": {
                "credentials_file": "/secrets/credentials.json",
                "token_file": "/secrets/token.json"
            }
        }
    }
    source = GDriveSource("test_gdrive", config)
    assert source.credentials_file == "/secrets/credentials.json"
    assert source.token_file == "/secrets/token.json"

def test_gdrive_source_path_handling():
    # Root path
    source = GDriveSource("gdrive", {"path": "/"})
    assert source.root_path == ""
    
    # Path without leading slash
    source = GDriveSource("gdrive", {"path": "folder/sub"})
    assert source.root_path == "/folder/sub"

def test_gdrive_source_get_credentials_existing_valid(gdrive_config, mock_creds):
    source = GDriveSource("test_gdrive", gdrive_config)
    
    with patch("os.path.exists", return_value=True), \
         patch("google.oauth2.credentials.Credentials.from_authorized_user_file", return_value=mock_creds):
        creds = source._get_credentials()
        assert creds == mock_creds
        assert source._creds == mock_creds

def test_gdrive_source_get_credentials_refresh(gdrive_config, mock_creds):
    source = GDriveSource("test_gdrive", gdrive_config)
    
    expired_creds = MagicMock()
    expired_creds.valid = False
    expired_creds.expired = True
    expired_creds.refresh_token = "refresh_token"
    
    with patch("os.path.exists", return_value=True), \
         patch("google.oauth2.credentials.Credentials.from_authorized_user_file", return_value=expired_creds), \
         patch("builtins.open", MagicMock()):
        creds = source._get_credentials()
        expired_creds.refresh.assert_called_once()
        assert source._creds == expired_creds

def test_gdrive_source_get_credentials_new_flow(gdrive_config, mock_creds):
    source = GDriveSource("test_gdrive", gdrive_config)
    
    mock_flow = MagicMock()
    mock_flow.run_local_server.return_value = mock_creds
    
    with patch("os.path.exists", side_effect=[False, True]), \
         patch("google_auth_oauthlib.flow.InstalledAppFlow.from_client_secrets_file", return_value=mock_flow), \
         patch("os.makedirs"), \
         patch("builtins.open", MagicMock()):
        creds = source._get_credentials()
        assert creds == mock_creds
        mock_flow.run_local_server.assert_called_once()

def test_gdrive_source_retry_operation_success(gdrive_config, mock_service):
    source = GDriveSource("test_gdrive", gdrive_config)
    
    mock_op = MagicMock()
    mock_execute = MagicMock()
    mock_execute.execute.return_value = "success"
    mock_op.return_value = mock_execute
    
    result = source._retry_operation(mock_op, "arg1", kwarg1="val1")
    assert result == "success"
    mock_op.assert_called_with("arg1", kwarg1="val1")
    mock_execute.execute.assert_called_once()

def test_gdrive_source_retry_operation_backoff(gdrive_config, mock_service):
    source = GDriveSource("test_gdrive", gdrive_config)
    
    mock_op = MagicMock()
    mock_execute = MagicMock()
    # First call fails with 429, second with 500, third succeeds
    mock_execute.execute.side_effect = [
        MockHttpError(429),
        MockHttpError(500),
        "success"
    ]
    mock_op.return_value = mock_execute
    
    with patch("time.sleep") as mock_sleep:
        result = source._retry_operation(mock_op, attempts=3, backoff=2.0)
        assert result == "success"
        assert mock_execute.execute.call_count == 3
        assert mock_sleep.call_count == 2
        mock_sleep.assert_has_calls([call(1.0), call(2.0)])

def test_gdrive_source_retry_operation_network_error(gdrive_config):
    source = GDriveSource("test_gdrive", gdrive_config)
    
    mock_op = MagicMock()
    mock_execute = MagicMock()
    mock_execute.execute.side_effect = [
        ConnectionError("fail"),
        "success"
    ]
    mock_op.return_value = mock_execute
    
    with patch("time.sleep") as mock_sleep:
        result = source._retry_operation(mock_op, attempts=3, backoff=2.0)
        assert result == "success"
        assert mock_execute.execute.call_count == 2
        mock_sleep.assert_called_with(1.0)

def test_gdrive_source_test_connection(gdrive_config, mock_service, mock_creds):
    source = GDriveSource("test_gdrive", gdrive_config)
    source._creds = mock_creds
    
    mock_about = MagicMock()
    mock_get = MagicMock()
    mock_get.execute.return_value = {"user": {"displayName": "Test User"}}
    mock_about.get.return_value = mock_get
    mock_service.about.return_value = mock_about
    
    assert source.test_connection() is True
    mock_about.get.assert_called_once()

def test_gdrive_source_test_connection_failure(gdrive_config, mock_service, mock_creds):
    source = GDriveSource("test_gdrive", gdrive_config)
    source._creds = mock_creds
    
    mock_about = MagicMock()
    mock_get = MagicMock()
    mock_get.execute.side_effect = MockHttpError(401)
    mock_about.get.return_value = mock_get
    mock_service.about.return_value = mock_about
    
    assert source.test_connection() is False

def test_gdrive_source_resolve_path_cycle(gdrive_config):
    source = GDriveSource("test_gdrive", gdrive_config)
    folder_map = {
        'id1': {'name': 'folder1', 'parent': 'id2'},
        'id2': {'name': 'folder2', 'parent': 'id1'}
    }
    # Should not infinite loop and should return some result
    path = source._resolve_path("file.txt", "id1", folder_map)
    assert path is not None
    assert "/folder1/" in path or "/folder2/" in path

def test_gdrive_source_scan(gdrive_config, mock_service, mock_creds):
    source = GDriveSource("test_gdrive", gdrive_config)
    source._creds = mock_creds
    
    # Mock folder map building
    mock_files = MagicMock()
    mock_service.files.return_value = mock_files
    
    # 1. Folders
    folder_list_mock = MagicMock()
    folder_list_mock.execute.return_value = {
        'files': [
            {'id': 'root_folder_id', 'name': 'test', 'parents': []},
            {'id': 'sub_folder_id', 'name': 'path', 'parents': ['root_folder_id']}
        ]
    }
    
    # 2. Files
    file_list_mock = MagicMock()
    file_list_mock.execute.return_value = {
        'files': [
            {
                'id': 'file1_id', 
                'name': 'file1.txt', 
                'size': '100', 
                'modifiedTime': '2023-10-27T10:00:00.000Z', 
                'mimeType': 'text/plain', 
                'parents': ['sub_folder_id']
            },
            {
                'id': 'doc1_id', 
                'name': 'GoogleDoc', 
                'size': '0', 
                'modifiedTime': '2023-10-27T11:00:00.000Z', 
                'mimeType': 'application/vnd.google-apps.document', 
                'parents': ['sub_folder_id']
            },
            {
                'id': 'outside_id', 
                'name': 'outside.txt', 
                'size': '100', 
                'modifiedTime': '2023-10-27T12:00:00.000Z', 
                'mimeType': 'text/plain', 
                'parents': ['root_folder_id'] # Path will be /test/outside.txt, while root_path is /test/path
            }
        ]
    }
    
    # Configure mock_files.list() to return different mocks based on query
    def list_side_effect(q=None, **kwargs):
        if "mimeType = 'application/vnd.google-apps.folder'" in q:
            return folder_list_mock
        else:
            return file_list_mock
            
    mock_files.list.side_effect = list_side_effect
    
    files = list(source.scan())
    
    assert len(files) == 2
    
    # file1.txt
    assert files[0].name == "file1.txt"
    assert files[0].size == 100
    assert files[0].source_path == "/test/path/file1.txt"
    assert files[0].mtime == datetime.fromisoformat('2023-10-27T10:00:00+00:00').timestamp()
    
    # GoogleDoc (Workspace file)
    assert files[1].name == "GoogleDoc.pdf" # Extension added
    assert files[1].mime_type == 'application/vnd.google-apps.document'
    assert files[1].source_path == "/test/path/GoogleDoc.pdf"

def test_gdrive_source_open_file_regular(gdrive_config, mock_service, mock_creds):
    source = GDriveSource("test_gdrive", gdrive_config)
    source._creds = mock_creds
    
    mock_files = MagicMock()
    mock_service.files.return_value = mock_files
    
    mock_get_media = MagicMock()
    mock_get_media.uri = "https://example.com/download"
    mock_files.get_media.return_value = mock_get_media
    
    mock_response = MagicMock()
    mock_response.raw.read.return_value = b"hello gdrive"
    mock_requests.get.return_value = mock_response
    
    with source._open_file("file123", "text/plain") as f:
        content = f.read()
        assert content == b"hello gdrive"
        
    mock_files.get_media.assert_called_with(fileId="file123")
    mock_requests.get.assert_called_with("https://example.com/download", headers={'Authorization': 'Bearer test_token'}, stream=True)

def test_gdrive_source_open_file_retry(gdrive_config, mock_service, mock_creds):
    source = GDriveSource("test_gdrive", gdrive_config)
    source._creds = mock_creds
    
    mock_files = MagicMock()
    mock_service.files.return_value = mock_files
    mock_get_media = MagicMock()
    mock_get_media.uri = "https://example.com/download"
    mock_files.get_media.return_value = mock_get_media
    
    mock_response = MagicMock()
    mock_response.raw.read.return_value = b"success content"
    
    # First attempt fails, second succeeds
    mock_requests.get.side_effect = [Exception("Network error"), mock_response]
    
    with patch("time.sleep") as mock_sleep:
        with source._open_file("file123", "text/plain") as f:
            assert f.read() == b"success content"
        
        assert mock_requests.get.call_count == 2
        mock_sleep.assert_called_with(1.0) # 2.0 ** 0

def test_gdrive_source_open_file_workspace(gdrive_config, mock_service, mock_creds):
    source = GDriveSource("test_gdrive", gdrive_config)
    source._creds = mock_creds
    
    mock_files = MagicMock()
    mock_service.files.return_value = mock_files
    
    mock_export = MagicMock()
    mock_export.uri = "https://example.com/export"
    mock_files.export.return_value = mock_export
    
    mock_response = MagicMock()
    mock_response.raw.read.return_value = b"pdf content"
    mock_requests.get.return_value = mock_response
    
    with source._open_file("doc123", "application/vnd.google-apps.document") as f:
        content = f.read()
        assert content == b"pdf content"
        
    mock_files.export.assert_called_with(fileId="doc123", mimeType="application/pdf")
    mock_requests.get.assert_called_with("https://example.com/export", headers={'Authorization': 'Bearer test_token'}, stream=True)

def test_gdrive_source_delete(gdrive_config, mock_service, mock_creds):
    source = GDriveSource("test_gdrive", gdrive_config)
    source._creds = mock_creds
    
    mock_files = MagicMock()
    mock_service.files.return_value = mock_files
    mock_delete = MagicMock()
    mock_files.delete.return_value = mock_delete
    
    handle = GDriveFileHandle("file.txt", 100, 0.0, "/path/file.txt", "file123", "text/plain", source)
    
    source.delete(handle)
    mock_files.delete.assert_called_with(fileId="file123")
    mock_delete.execute.assert_called_once()

def test_gdrive_file_handle_read(gdrive_config, mock_service, mock_creds):
    source = GDriveSource("test_gdrive", gdrive_config)
    source._creds = mock_creds
    
    mock_files = MagicMock()
    mock_service.files.return_value = mock_files
    mock_get_media = MagicMock()
    mock_get_media.uri = "https://example.com/download"
    mock_files.get_media.return_value = mock_get_media
    
    mock_response = MagicMock()
    mock_response.raw.read.return_value = b"handle read"
    mock_requests.get.return_value = mock_response
    
    handle = GDriveFileHandle("file.txt", 100, 0.0, "/path/file.txt", "file123", "text/plain", source)
    assert handle.read() == b"handle read"

def test_gdrive_streaming_reader():
    mock_response = MagicMock()
    mock_response.raw.read.return_value = b"data"
    
    reader = GDriveStreamingReader(mock_response)
    assert reader.read(4) == b"data"
    assert reader.readable() is True
    
    reader.close()
    mock_response.close.assert_called_once()
