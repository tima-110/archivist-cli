import logging
import time
import io
from typing import Iterator, BinaryIO, Any, Dict, Optional, cast
from datetime import datetime, timezone

import dropbox
from dropbox.exceptions import ApiError, NetworkError, AuthError, RateLimitError
from dropbox.files import FileMetadata

from archivist.sources.base import Source, FileHandle

logger = logging.getLogger(__name__)

class DropboxFileHandle(FileHandle):
    """
    Dropbox implementation of FileHandle.
    """
    def __init__(self, name: str, size: int, mtime: float, source_path: str, source: 'DropboxSource', relative_path: str = ""):
        super().__init__(name, size, mtime, source_path, relative_path)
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
        return self.source._open_file(self.source_path)

class DropboxStreamingReader(io.IOBase):
    """
    A file-like object that wraps a requests.Response from Dropbox
    to ensure both the response and its raw stream are handled properly.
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

class DropboxSource(Source):
    """
    Source implementation for Dropbox using the official SDK.
    """
    def __init__(self, name: str, config: Dict[str, Any]):
        super().__init__(name, config)
        self.root_path = config.get("path", "")
        # Dropbox API expects root to be empty string, but nested paths must start with /
        if self.root_path == "/":
            self.root_path = ""
        elif self.root_path and not self.root_path.startswith("/"):
            self.root_path = f"/{self.root_path}"
        
        # Resolve authentication
        self.access_token = ""
        secrets_key = config.get("secrets_key")
        if secrets_key:
            secrets = config.get("secrets", {})
            auth_info = secrets.get(secrets_key, {})
            if isinstance(auth_info, dict):
                # Try common names for token
                self.access_token = auth_info.get("token", auth_info.get("password", ""))
            elif isinstance(auth_info, str):
                self.access_token = auth_info

        self._client: Optional[dropbox.Dropbox] = None

    @property
    def client(self) -> dropbox.Dropbox:
        """
        Lazy initialization of the Dropbox client.
        """
        if self._client is None:
            if not self.access_token:
                logger.error(f"No access token found for Dropbox source '{self.name}'")
                raise ValueError(f"No access token found for Dropbox source '{self.name}'")
            self._client = dropbox.Dropbox(self.access_token)
        return self._client

    def _retry_operation(self, operation, *args, attempts=3, backoff=2.0, **kwargs):
        """
        Retry a Dropbox operation with exponential backoff.
        """
        last_error = None
        for attempt in range(attempts):
            try:
                return operation(*args, **kwargs)
            except (NetworkError, RateLimitError) as e:
                last_error = e
                if attempt < attempts - 1:
                    sleep_time = backoff ** attempt
                    if isinstance(e, RateLimitError):
                        # RateLimitError might have a retry_after attribute
                        sleep_time = getattr(e, 'retry_after', sleep_time)
                    
                    logger.warning(
                        f"Dropbox network/rate error for '{self.name}': {e}. "
                        f"Retrying in {sleep_time:.2f}s... (Attempt {attempt + 1}/{attempts})"
                    )
                    time.sleep(sleep_time)
            except ApiError as e:
                last_error = e
                # Retry on 5xx server errors
                if (attempt < attempts - 1 and 
                    hasattr(e, 'status_code') and 
                    500 <= e.status_code < 600):
                    sleep_time = backoff ** attempt
                    logger.warning(
                        f"Dropbox API server error for '{self.name}': {e}. "
                        f"Retrying in {sleep_time:.2f}s... (Attempt {attempt + 1}/{attempts})"
                    )
                    time.sleep(sleep_time)
                else:
                    # Permanent API errors are not retried
                    raise e
            except Exception as e:
                # Unexpected errors are not retried by default
                raise e
        
        if last_error:
            raise last_error

    def scan(self) -> Iterator[FileHandle]:
        """
        Recursively scan the Dropbox folder for files.
        """
        if not self.access_token:
            logger.error(f"Source '{self.name}' is missing an access token")
            return

        try:
            # files_list_folder path should be empty string for root, or start with /
            result = self._retry_operation(
                self.client.files_list_folder, 
                self.root_path, 
                recursive=True
            )
            
            while True:
                for entry in result.entries:
                    if isinstance(entry, FileMetadata):
                        # Preserve client_modified as mtime (UTC)
                        # Dropbox SDK returns naive datetime objects assumed to be UTC
                        mtime = entry.client_modified.replace(tzinfo=timezone.utc).timestamp()

                        # Compute relative path by stripping root_path prefix
                        relative_path = entry.path_lower
                        if self.root_path:
                            normalized_root = self.root_path.rstrip('/')
                            if entry.path_lower.startswith(normalized_root + "/"):
                                relative_path = entry.path_lower[len(normalized_root) + 1:]
                            elif entry.path_lower == normalized_root:
                                relative_path = entry.name.lower()
                        elif entry.path_lower.startswith("/"):
                            relative_path = entry.path_lower.lstrip("/")

                        yield DropboxFileHandle(
                            name=entry.name,
                            size=entry.size,
                            mtime=mtime,
                            source_path=entry.path_lower, # Use lower case path as unique identifier
                            source=self,
                            relative_path=relative_path
                        )
                
                if not result.has_more:
                    break
                
                result = self._retry_operation(
                    self.client.files_list_folder_continue, 
                    result.cursor
                )
                
        except AuthError as e:
            logger.error(f"Authentication failed for Dropbox source '{self.name}': {e}")
        except ApiError as e:
            logger.error(f"API error scanning Dropbox source '{self.name}': {e}")
        except Exception as e:
            logger.error(f"Unexpected error scanning Dropbox source '{self.name}': {e}")

    def _open_file(self, path: str) -> BinaryIO:
        """
        Open a file for streaming using files_download.
        """
        # files_download returns (FileMetadata, requests.Response)
        _, response = self._retry_operation(self.client.files_download, path)
        return cast(BinaryIO, DropboxStreamingReader(response))

    def test_connection(self) -> bool:
        """
        Test if the Dropbox source is accessible and credentials are valid.
        """
        if not self.access_token:
            return False
            
        try:
            # users_get_current_account is a lightweight call to verify access
            self._retry_operation(self.client.users_get_current_account, attempts=1)
            return True
        except Exception as e:
            logger.error(f"Dropbox connection test failed for '{self.name}': {e}")
            return False

    def delete(self, file_handle: FileHandle) -> None:
        """
        Delete a file from Dropbox.
        """
        try:
            self._retry_operation(self.client.files_delete_v2, file_handle.source_path)
            logger.info(f"Deleted source file from Dropbox: {file_handle.source_path}")
        except ApiError as e:
            logger.error(f"Failed to delete {file_handle.source_path} from Dropbox: {e}")
            raise
