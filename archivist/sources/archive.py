import logging
import zipfile
import tarfile
import tempfile
from pathlib import Path
from typing import Iterator, BinaryIO, Any, Dict

from archivist.sources.base import Source, FileHandle

logger = logging.getLogger(__name__)

class ArchiveFileHandle(FileHandle):
    """
    FileHandle for a file extracted from an archive.
    
    The source_path is formatted as: archive://{abs_path_to_archive}::{internal_path}
    """
    def __init__(self, path: Path, archive_path: str, internal_path: str):
        # path is the local path to the extracted file
        try:
            st = path.stat()
            size = st.st_size
            mtime = st.st_mtime
        except (OSError, PermissionError):
            size = 0
            mtime = 0
            
        source_path = f"archive://{archive_path}::{internal_path}"
        super().__init__(path.name, size, mtime, source_path, relative_path=internal_path)
        self.path = path

    def read(self, chunk_size: int = -1) -> bytes:
        """
        Read data from the extracted file.
        """
        with self.path.open("rb") as f:
            return f.read(chunk_size)

    def open(self) -> BinaryIO:
        """
        Open the extracted file for binary reading.
        """
        return self.path.open("rb")

class ArchiveSource(Source):
    """
    Source implementation for compressed archives.
    Extracts archives to a temporary directory and presents contents as a virtual source.
    Supports .zip, .tar, .tar.gz, .tar.bz2
    """
    def scan(self) -> Iterator[FileHandle]:
        """
        Scan the configured path for archives, extract them, and yield internal files.
        """
        source_path_str = self.config.get("path")
        if not source_path_str:
            logger.error(f"Archive source '{self.name}' is missing 'path' configuration")
            return

        base_path = Path(source_path_str).expanduser()
        
        # Identify archive files to process
        archives = []
        if base_path.is_file():
            if self._is_supported_archive(base_path):
                archives.append(base_path)
        elif base_path.is_dir():
            # Recursively find archives in the directory
            for p in base_path.rglob("*"):
                if p.is_file() and self._is_supported_archive(p):
                    archives.append(p)
        else:
            logger.error(f"Archive source path {base_path} not found")
            return

        for archive_path in archives:
            abs_archive_path = str(archive_path.absolute())
            logger.info(f"Processing archive: {abs_archive_path}")
            
            # Create a temporary directory for extraction
            # Using TemporaryDirectory as a context manager ensures cleanup
            with tempfile.TemporaryDirectory(prefix="archivist_") as tmp_dir:
                try:
                    self._extract_archive(archive_path, tmp_dir)
                    
                    # Scan extracted files
                    tmp_path = Path(tmp_dir)
                    # We use rglob("*") to find all files in the extracted content
                    for p in tmp_path.rglob("*"):
                        if p.is_file():
                            try:
                                rel_path = p.relative_to(tmp_path)
                                yield ArchiveFileHandle(p, abs_archive_path, str(rel_path))
                            except Exception as e:
                                logger.error(f"Error yielding file {p} from archive {archive_path}: {e}")
                except Exception as e:
                    logger.error(f"Failed to extract archive {archive_path}: {e}")
                    continue

    def _is_supported_archive(self, path: Path) -> bool:
        """
        Check if the file is a supported archive based on extension.
        Supports: .zip, .tar, .tar.gz, .tgz, .tar.bz2, .tbz2
        """
        lower_name = path.name.lower()
        supported_extensions = [
            ".zip", 
            ".tar", 
            ".tar.gz", 
            ".tgz", 
            ".tar.bz2", 
            ".tbz2"
        ]
        return any(lower_name.endswith(ext) for ext in supported_extensions)

    def _extract_archive(self, archive_path: Path, dest_dir: str) -> None:
        """
        Extract the archive to the destination directory.
        """
        lower_name = archive_path.name.lower()
        dest_path = Path(dest_dir).resolve()
        
        if lower_name.endswith(".zip") or zipfile.is_zipfile(archive_path):
            with zipfile.ZipFile(archive_path, 'r') as zip_ref:
                # Validate members to prevent Zip Slip
                safe_members = []
                for member in zip_ref.infolist():
                    # Path(dest_path / filename).resolve() will resolve '..' and ensure it's within dest_path
                    try:
                        target_path = (dest_path / member.filename).resolve()
                        if target_path.is_relative_to(dest_path):
                            safe_members.append(member)
                        else:
                            logger.warning(f"Skipping potentially unsafe member {member.filename} in {archive_path}")
                    except (OSError, ValueError):
                        logger.warning(f"Skipping invalid member path {member.filename} in {archive_path}")
                
                zip_ref.extractall(dest_dir, members=safe_members)
                
        elif tarfile.is_tarfile(archive_path):
            # 'r:*' opens with transparent compression for gzip and bz2
            with tarfile.open(archive_path, 'r:*') as tar_ref:
                # Use data filter for Python 3.12+ to prevent Zip Slip and other issues
                # Check for hasattr(tarfile, 'data_filter') is the recommended way to check for PEP 706 support
                if hasattr(tarfile, "data_filter"):
                    tar_ref.extractall(dest_dir, filter='data')
                else:
                    # Manual validation for older Python versions
                    safe_members = []
                    for member in tar_ref.getmembers():
                        try:
                            target_path = (dest_path / member.name).resolve()
                            if target_path.is_relative_to(dest_path):
                                safe_members.append(member)
                            else:
                                logger.warning(f"Skipping potentially unsafe member {member.name} in {archive_path}")
                        except (OSError, ValueError):
                            logger.warning(f"Skipping invalid member path {member.name} in {archive_path}")
                    
                    tar_ref.extractall(dest_dir, members=safe_members)
        else:
            raise ValueError(f"Unsupported or invalid archive format: {archive_path}")

    def test_connection(self) -> bool:
        """
        Test if the archive path is accessible.
        """
        try:
            source_path_str = self.config.get("path")
            if not source_path_str:
                return False
            p = Path(source_path_str).expanduser()
            return p.exists()
        except Exception:
            return False
