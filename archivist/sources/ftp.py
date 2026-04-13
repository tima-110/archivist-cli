import ftplib
import logging
import time
import io
import socket
from typing import Iterator, BinaryIO, Any, Dict, Optional, List, cast
from datetime import datetime, timezone

from archivist.sources.base import Source, FileHandle

logger = logging.getLogger(__name__)

class FTPFileHandle(FileHandle):
    """
    FTP implementation of FileHandle.
    """
    def __init__(self, name: str, size: int, mtime: float, source_path: str, source: 'FTPSource', relative_path: str = ""):
        super().__init__(name, size, mtime, source_path, relative_path)
        self.source = source

    def read(self, chunk_size: int = -1) -> bytes:
        """
        Read data from the file.
        Note: This opens and closes a new FTP connection for the download.
        For efficient streaming, use the open() method.
        """
        with self.open() as f:
            return f.read(chunk_size)

    def open(self) -> BinaryIO:
        """
        Open the file for binary reading.
        Returns a file-like object that must be closed by the caller.
        """
        return self.source._open_file(self.source_path)

class FTPStreamingReader(io.IOBase):
    """
    A file-like object that reads from an FTP data socket and 
    closes the control connection when done.
    """
    def __init__(self, sock: socket.socket, ftp: ftplib.FTP):
        self.sock = sock
        self.ftp = ftp
        self._file = sock.makefile('rb')

    def read(self, size: int = -1) -> bytes:
        return self._file.read(size)

    def readable(self) -> bool:
        return True

    def close(self) -> None:
        if not getattr(self, 'closed', False):
            try:
                self._file.close()
            except Exception:
                pass
            try:
                self.sock.close()
            except Exception:
                pass
            try:
                # Expecting a 226 Transfer complete after closing the data connection
                # Some servers send it after the socket is closed.
                self.ftp.voidresp()
            except Exception:
                pass
            try:
                self.ftp.quit()
            except Exception:
                try:
                    self.ftp.close()
                except Exception:
                    pass
            super().close()

class FTPSource(Source):
    """
    Source implementation for FTP/FTPS servers.
    """
    def __init__(self, name: str, config: Dict[str, Any]):
        super().__init__(name, config)
        self.host = config.get("host")
        self.port = config.get("port", 21)
        self.user = config.get("user", "anonymous")
        self.use_tls = config.get("use_tls", False)
        self.remote_path = config.get("remote_path", ".")
        
        # Resolve authentication
        self.password = ""
        secrets_key = config.get("secrets_key")
        if secrets_key:
            # Look for secrets in the 'secrets' key of the configuration
            secrets = config.get("secrets", {})
            auth_info = secrets.get(secrets_key, {})
            if isinstance(auth_info, dict):
                self.user = auth_info.get("username", self.user)
                self.password = auth_info.get("password", "")
            elif isinstance(auth_info, str):
                self.password = auth_info

    def _get_connection(self) -> ftplib.FTP:
        """
        Create and return a new FTP/FTPS connection.
        """
        if self.use_tls:
            ftp = ftplib.FTP_TLS()
        else:
            ftp = ftplib.FTP()
        
        ftp.connect(self.host, self.port, timeout=30)
        ftp.login(self.user, self.password)
        
        if self.use_tls:
            ftp.prot_p() # Ensure secure data connection
            
        return ftp

    def _retry_operation(self, operation, *args, attempts=3, backoff=2.0, **kwargs):
        """
        Retry an FTP operation with exponential backoff.
        """
        last_error = None
        # Ensure we have a tuple of exceptions
        catch_exceptions = ftplib.all_errors
        if not isinstance(catch_exceptions, tuple):
            catch_exceptions = (catch_exceptions,)
        catch_exceptions += (socket.error, IOError)

        for attempt in range(attempts):
            try:
                return operation(*args, **kwargs)
            except catch_exceptions as e:
                last_error = e
                if attempt < attempts - 1:
                    sleep_time = backoff ** attempt
                    logger.warning(f"FTP error for '{self.name}': {e}. Retrying in {sleep_time:.2f}s... (Attempt {attempt + 1}/{attempts})")
                    time.sleep(sleep_time)
        raise last_error

    def scan(self) -> Iterator[FileHandle]:
        """
        Recursively scan the FTP server for files.
        """
        if not self.host:
            logger.error(f"Source '{self.name}' is missing 'host' configuration")
            return

        try:
            # We open one connection for the scan to be efficient
            ftp = self._retry_operation(self._get_connection)
            try:
                yield from self._scan_recursive(ftp, self.remote_path)
            finally:
                try:
                    ftp.quit()
                except Exception:
                    try:
                        ftp.close()
                    except Exception:
                        pass
        except Exception as e:
            logger.error(f"Error scanning FTP source '{self.name}': {e}")

    def _scan_recursive(self, ftp: ftplib.FTP, current_path: str) -> Iterator[FileHandle]:
        """
        Recursively scan a directory on the FTP server using an existing connection.
        """
        try:
            # Try MLSD first as per requirements
            try:
                items = list(ftp.mlsd(current_path))
                for name, facts in items:
                    if name in ('.', '..'):
                        continue
                    
                    # Ensure path separator is correct
                    full_path = f"{current_path}/{name}".replace("//", "/")
                    
                    item_type = facts.get('type')
                    if item_type == 'dir':
                        yield from self._scan_recursive(ftp, full_path)
                    elif item_type in ('file', 'OS.unix=file'):
                        size = int(facts.get('size', 0))
                        mtime_str = facts.get('modify')
                        mtime = 0.0
                        if mtime_str:
                            try:
                                # MLSD modify format: YYYYMMDDHHMMSS[.sss] (UTC)
                                # We take the first 14 characters for YYYYMMDD%H%M%S
                                dt = datetime.strptime(mtime_str[:14], "%Y%m%d%H%M%S")
                                mtime = dt.replace(tzinfo=timezone.utc).timestamp()
                            except ValueError:
                                pass

                        # Compute relative path by stripping remote_path prefix
                        rel_path = full_path
                        base = self.remote_path.rstrip('/')
                        if base and full_path.startswith(base + "/"):
                            rel_path = full_path[len(base) + 1:]
                        elif base and full_path == base:
                            rel_path = name
                        elif full_path.startswith("/"):
                            rel_path = full_path.lstrip("/")

                        yield FTPFileHandle(name, size, mtime, full_path, self, relative_path=rel_path)
            except ftplib.error_perm as e:
                # If MLSD is not supported (usually 500 or 502), fallback to LIST
                if any(err_code in str(e) for err_code in ('500', '502')):
                    yield from self._list_dir_fallback(ftp, current_path)
                else:
                    raise
        except Exception as e:
            logger.error(f"Error scanning directory '{current_path}' on '{self.name}': {e}")

    def _list_dir_fallback(self, ftp: ftplib.FTP, path: str) -> Iterator[FileHandle]:
        """
        Fallback to LIST command if MLSD is not supported.
        Basic parser for Unix-style LIST output.
        """
        lines: List[str] = []
        ftp.retrlines(f"LIST {path}", lines.append)
        
        for line in lines:
            # Basic parser for Unix-style LIST output:
            # -rw-r--r--    1 user     group     1234 Jan  1 12:34 filename
            parts = line.split(None, 8)
            if len(parts) < 9:
                continue
                
            perms = parts[0]
            name = parts[8]
            
            if name in ('.', '..'):
                continue
                
            full_path = f"{path}/{name}".replace("//", "/")
            
            if perms.startswith('d'):
                # For directories, we need to recurse. 
                # Note: We use the same FTP connection but it's okay because we're not 
                # doing multiple transfers at once.
                yield from self._list_dir_fallback(ftp, full_path)
            elif perms.startswith('-'):
                try:
                    size = int(parts[4])
                except ValueError:
                    size = 0
                
                # LIST doesn't provide a reliably parseable timestamp without more complexity.
                # MDTM could be used for files individually but it's inefficient for scan.
                mtime = 0.0

                # Compute relative path by stripping remote_path prefix
                rel_path = full_path
                base = self.remote_path.rstrip('/')
                if base and full_path.startswith(base + "/"):
                    rel_path = full_path[len(base) + 1:]
                elif base and full_path == base:
                    rel_path = name
                elif full_path.startswith("/"):
                    rel_path = full_path.lstrip("/")

                yield FTPFileHandle(name, size, mtime, full_path, self, relative_path=rel_path)

    def _open_file(self, path: str) -> BinaryIO:
        """
        Open a file for streaming by establishing a new data connection.
        """
        ftp = self._retry_operation(self._get_connection)
        
        # Ensure binary mode
        ftp.voidcmd('TYPE I')
        
        # ntransfercmd returns a socket and the expected size
        sock, _ = self._retry_operation(ftp.ntransfercmd, f"RETR {path}")
        
        # Return a reader that closes everything when done
        return cast(BinaryIO, FTPStreamingReader(sock, ftp))

    def test_connection(self) -> bool:
        """
        Test if the FTP server is accessible and credentials are valid.
        """
        try:
            ftp = self._retry_operation(self._get_connection, attempts=1)
            try:
                ftp.quit()
            except Exception:
                ftp.close()
            return True
        except Exception as e:
            logger.error(f"FTP connection test failed for '{self.name}': {e}")
            return False
