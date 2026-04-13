import logging
import time
import io
import os
from typing import Iterator, BinaryIO, Any, Dict, Optional, cast
from datetime import datetime, timezone

# Google API client imports
try:
    import requests
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaIoBaseDownload
    from googleapiclient.errors import HttpError
except ImportError:
    # These will be missing if the package is not installed.
    # We'll handle this by failing at runtime with a clear error.
    pass

from archivist.sources.base import Source, FileHandle

logger = logging.getLogger(__name__)

# Constants for Google Workspace file export
WORKSPACE_MIME_TYPES = {
    'application/vnd.google-apps.document': 'application/pdf',
    'application/vnd.google-apps.spreadsheet': 'application/pdf',
    'application/vnd.google-apps.presentation': 'application/pdf',
}

# Mapping of Workspace MIME types to their exported extensions
WORKSPACE_EXTENSIONS = {
    'application/vnd.google-apps.document': '.pdf',
    'application/vnd.google-apps.spreadsheet': '.pdf',
    'application/vnd.google-apps.presentation': '.pdf',
}

class GDriveFileHandle(FileHandle):
    """
    Google Drive implementation of FileHandle.
    """
    def __init__(
        self,
        name: str,
        size: int,
        mtime: float,
        source_path: str,
        file_id: str,
        mime_type: str,
        source: 'GDriveSource',
        relative_path: str = ""
    ):
        super().__init__(name, size, mtime, source_path, relative_path)
        self.file_id = file_id
        self.mime_type = mime_type
        self.source = source

    def read(self, chunk_size: int = -1) -> bytes:
        """
        Read data from the file.
        """
        with self.open() as f:
            return f.read(chunk_size)

    def open(self) -> BinaryIO:
        """
        Open the file for binary reading.
        Returns a file-like object that must be closed by the caller.
        """
        return self.source._open_file(self.file_id, self.mime_type)

class GDriveStreamingReader(io.IOBase):
    """
    A file-like object that wraps a requests.Response from Google Drive
    to provide true streaming downloads.
    """
    def __init__(self, response: Any):
        self.response = response
        self.raw = response.raw

    def read(self, size: int = -1) -> bytes:
        return self.raw.read(size)

    def readable(self) -> bool:
        return True

    def close(self) -> None:
        if not getattr(self, 'closed', False):
            try:
                self.response.close()
            except Exception:
                pass
            super().close()

class GDriveSource(Source):
    """
    Source implementation for Google Drive using the V3 API.
    Supports recursive scanning, streaming downloads, and Workspace file exporting.
    """
    def __init__(self, name: str, config: Dict[str, Any]):
        super().__init__(name, config)
        
        # Authentication config
        self.credentials_file = config.get("credentials_file")
        self.token_file = config.get("token_file")
        
        # Fallback to secrets if not directly in config
        if not self.credentials_file or not self.token_file:
            secrets_key = config.get("secrets_key")
            if secrets_key:
                secrets = config.get("secrets", {})
                auth_info = secrets.get(secrets_key, {})
                if isinstance(auth_info, dict):
                    self.credentials_file = self.credentials_file or auth_info.get("credentials_file")
                    self.token_file = self.token_file or auth_info.get("token_file")

        self.root_path = config.get("path", "")
        if self.root_path == "/":
            self.root_path = ""
        elif self.root_path and not self.root_path.startswith("/"):
            self.root_path = f"/{self.root_path}"

        self._service = None
        self._creds = None

    def _get_credentials(self) -> Credentials:
        """
        Load, refresh or create OAuth2 credentials.
        """
        if self._creds and self._creds.valid:
            return self._creds

        creds = None
        # Load existing token if available
        token_path = os.path.expanduser(self.token_file) if self.token_file else None
        if token_path and os.path.exists(token_path):
            try:
                creds = Credentials.from_authorized_user_file(token_path)
            except Exception as e:
                logger.warning(f"Could not load token from {token_path}: {e}")

        # Refresh or authenticate
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except Exception as e:
                    logger.error(f"Failed to refresh GDrive token for '{self.name}': {e}")
                    creds = None
            
            if not creds:
                if not self.credentials_file:
                    raise ValueError(f"Credentials file missing for GDrive source '{self.name}'")
                
                creds_path = os.path.expanduser(self.credentials_file)
                if not os.path.exists(creds_path):
                    raise ValueError(f"Credentials file not found: {creds_path}")
                
                # Interactive flow for first-time authentication
                flow = InstalledAppFlow.from_client_secrets_file(
                    creds_path, 
                    scopes=['https://www.googleapis.com/auth/drive.readonly']
                )
                creds = flow.run_local_server(port=0)
            
            # Save the refreshed/new token
            if creds and token_path:
                os.makedirs(os.path.dirname(token_path), exist_ok=True)
                with open(token_path, 'w') as token:
                    token.write(creds.to_json())
        
        self._creds = creds
        return creds

    @property
    def service(self):
        """
        Lazy-loaded Drive API service.
        """
        if self._service is None:
            creds = self._get_credentials()
            self._service = build('drive', 'v3', credentials=creds)
        return self._service

    def _retry_operation(self, operation, *args, attempts=3, backoff=2.0, **kwargs):
        """
        Retry a GDrive operation with exponential backoff.
        """
        last_error = None
        for attempt in range(attempts):
            try:
                return operation(*args, **kwargs).execute()
            except HttpError as e:
                last_error = e
                # Retry on 5xx server errors or 429 rate limits
                if attempt < attempts - 1 and (e.resp.status >= 500 or e.resp.status == 429):
                    sleep_time = backoff ** attempt
                    logger.warning(
                        f"GDrive API error {e.resp.status} for '{self.name}': {e}. "
                        f"Retrying in {sleep_time:.2f}s... (Attempt {attempt + 1}/{attempts})"
                    )
                    time.sleep(sleep_time)
                else:
                    raise
            except (TimeoutError, ConnectionError) as e:
                last_error = e
                if attempt < attempts - 1:
                    sleep_time = backoff ** attempt
                    logger.warning(
                        f"GDrive network error for '{self.name}': {e}. "
                        f"Retrying in {sleep_time:.2f}s... (Attempt {attempt + 1}/{attempts})"
                    )
                    time.sleep(sleep_time)
                else:
                    raise
            except Exception:
                raise
        
        if last_error:
            raise last_error

    def scan(self) -> Iterator[FileHandle]:
        """
        Recursively scan the Google Drive for files.
        """
        try:
            # 1. Build folder map to resolve paths
            folder_map = self._build_folder_map()
            
            # 2. List all non-folder, non-trashed files
            query = "trashed = false and mimeType != 'application/vnd.google-apps.folder'"
            
            page_token = None
            while True:
                results = self._retry_operation(
                    self.service.files().list,
                    q=query,
                    spaces='drive',
                    fields='nextPageToken, files(id, name, size, modifiedTime, mimeType, parents)',
                    pageToken=page_token
                )
                
                for item in results.get('files', []):
                    file_id = item['id']
                    name = item['name']
                    mime_type = item['mimeType']
                    
                    # Convert ISO 8601 modifiedTime to Unix timestamp
                    mtime_str = item.get('modifiedTime')
                    if mtime_str:
                        # GDrive ISO format: 2023-10-27T10:00:00.000Z
                        # Python 3.11+ fromisoformat handles 'Z' suffix.
                        mtime = datetime.fromisoformat(mtime_str.replace('Z', '+00:00')).timestamp()
                    else:
                        mtime = time.time()
                    
                    size = int(item.get('size', 0))
                    
                    # Handle Workspace files: export as PDF
                    if mime_type in WORKSPACE_MIME_TYPES:
                        ext = WORKSPACE_EXTENSIONS[mime_type]
                        if not name.lower().endswith(ext):
                            name += ext
                    
                    # Resolve full path using folder_map
                    parents = item.get('parents', [])
                    parent_id = parents[0] if parents else None
                    path = self._resolve_path(name, parent_id, folder_map)

                    # Compute relative path by stripping root_path prefix
                    relative_path = path
                    if self.root_path:
                        normalized_root = self.root_path.rstrip('/')
                        if path.startswith(normalized_root + "/"):
                            relative_path = path[len(normalized_root) + 1:]
                        elif path == normalized_root:
                            relative_path = name
                    elif path.startswith("/"):
                        relative_path = path.lstrip("/")
                    
                    # Apply root_path filter if defined
                    if self.root_path:
                        normalized_root = self.root_path.rstrip('/')
                        if path != normalized_root and not path.startswith(normalized_root + "/"):
                            continue
                    
                    yield GDriveFileHandle(
                        name=name,
                        size=size,
                        mtime=mtime,
                        source_path=path,
                        file_id=file_id,
                        mime_type=mime_type,
                        source=self,
                        relative_path=relative_path
                    )
                
                page_token = results.get('nextPageToken')
                if not page_token:
                    break
                    
        except Exception as e:
            logger.error(f"Error scanning GDrive source '{self.name}': {e}")

    def _build_folder_map(self) -> Dict[str, Dict[str, Any]]:
        """
        Fetch all folders to construct a hierarchy for path resolution.
        """
        folder_map = {}
        query = "mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        page_token = None
        
        while True:
            results = self._retry_operation(
                self.service.files().list,
                q=query,
                spaces='drive',
                fields='nextPageToken, files(id, name, parents)',
                pageToken=page_token
            )
            
            for folder in results.get('files', []):
                parents = folder.get('parents', [])
                folder_map[folder['id']] = {
                    'name': folder['name'],
                    'parent': parents[0] if parents else None
                }
            
            page_token = results.get('nextPageToken')
            if not page_token:
                break
        return folder_map

    def _resolve_path(self, name: str, parent_id: Optional[str], folder_map: Dict[str, Dict[str, Any]]) -> str:
        """
        Build full path string from the folder hierarchy.
        """
        parts = [name]
        curr_id = parent_id
        
        # Guard against potential cycles or extreme depth
        for _ in range(100):
            if not curr_id or curr_id not in folder_map:
                break
            folder = folder_map[curr_id]
            parts.append(folder['name'])
            curr_id = folder['parent']
            
        parts.reverse()
        return "/" + "/".join(parts)

    def _open_file(self, file_id: str, mime_type: str) -> BinaryIO:
        """
        Open a GDrive file for streaming download.
        Uses requests for true streaming support.
        """
        creds = self._get_credentials()
        if not creds.valid:
            creds.refresh(Request())
            
        if mime_type in WORKSPACE_MIME_TYPES:
            target_mime = WORKSPACE_MIME_TYPES[mime_type]
            request = self.service.files().export(fileId=file_id, mimeType=target_mime)
        else:
            request = self.service.files().get_media(fileId=file_id)
            
        headers = {'Authorization': f'Bearer {creds.token}'}
        
        # 3 attempts for the download request itself
        for attempt in range(3):
            try:
                response = requests.get(request.uri, headers=headers, stream=True)
                response.raise_for_status()
                return cast(BinaryIO, GDriveStreamingReader(response))
            except Exception as e:
                if attempt == 2:
                    raise
                logger.warning(f"Download attempt {attempt+1} failed for {file_id}: {e}")
                time.sleep(2.0 ** attempt)
        
        raise RuntimeError("Failed to open file after retries")

    def test_connection(self) -> bool:
        """
        Verify that the GDrive connection and credentials are working.
        """
        try:
            # lightweight call to verify access
            self._retry_operation(self.service.about().get, fields='user', attempts=1)
            return True
        except Exception as e:
            logger.error(f"GDrive connection test failed for '{self.name}': {e}")
            return False

    def delete(self, file_handle: FileHandle) -> None:
        """
        Permanently delete a file from Google Drive.
        """
        try:
            file_id = cast(GDriveFileHandle, file_handle).file_id
            self._retry_operation(self.service.files().delete, fileId=file_id)
            logger.info(f"Deleted source file from GDrive: {file_handle.source_path} ({file_id})")
        except Exception as e:
            logger.error(f"Failed to delete {file_handle.source_path} from GDrive: {e}")
            raise
