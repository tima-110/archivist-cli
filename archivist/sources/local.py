import logging
import fnmatch
from pathlib import Path
from typing import Iterator, BinaryIO, List, Set, Any, Dict

from archivist.sources.base import Source, FileHandle

logger = logging.getLogger(__name__)

class LocalFileHandle(FileHandle):
    """
    Local filesystem implementation of FileHandle.
    """
    def __init__(self, path: Path, source_path: str, relative_path: str = ""):
        # Use .stat() to follow symlinks for metadata
        try:
            st = path.stat()
            size = st.st_size
            mtime = st.st_mtime
        except (OSError, PermissionError):
            size = 0
            mtime = 0

        super().__init__(path.name, size, mtime, source_path, relative_path)
        self.path = path

    def read(self, chunk_size: int = -1) -> bytes:
        """
        Read data from the file.
        Note: This opens and closes the file for each call.
        For efficient streaming, use the open() method.
        """
        with self.path.open("rb") as f:
            return f.read(chunk_size)

    def open(self) -> BinaryIO:
        """
        Open the file for binary reading.
        Returns a file-like object that should be used as a context manager.
        """
        return self.path.open("rb")

class LocalSource(Source):
    """
    Source implementation for the local filesystem.
    """
    def scan(self) -> Iterator[FileHandle]:
        """
        Recursively scan the local path for files.
        Handles symlinks and detects cycles.
        """
        source_path_str = self.config.get("path")
        if not source_path_str:
            logger.error(f"Source '{self.name}' is missing 'path' configuration")
            return

        base_path = Path(source_path_str).expanduser()
        if not base_path.is_dir():
            logger.error(f"Source path {base_path} is not a directory or does not exist")
            return

        # Exclusion patterns from the configuration
        exclusions = self.config.get("exclusions", {})
        exclusion_patterns = exclusions.get("patterns", [])
        
        visited_real_paths: Set[Path] = set()
        paths_to_process = [base_path]
        
        while paths_to_process:
            current_root = paths_to_process.pop(0)
            
            try:
                real_root = current_root.resolve()
            except (OSError, RuntimeError) as e:
                logger.warning(f"Could not resolve path {current_root}: {e}")
                continue

            if real_root in visited_real_paths:
                continue
            
            visited_real_paths.add(real_root)

            try:
                # Use rglob('*') for recursive scanning as per requirements
                for p in current_root.rglob('*'):
                    if self._should_exclude(p, base_path, exclusion_patterns):
                        continue
                    
                    try:
                        if p.is_symlink():
                            if p.is_dir():
                                # Follow symlinked directory by adding it to the queue
                                paths_to_process.append(p)
                            elif p.is_file():
                                abs_path = str(p.absolute())
                                try:
                                    rel = str(p.relative_to(base_path))
                                except ValueError:
                                    rel = ""
                                yield LocalFileHandle(p, abs_path, relative_path=rel)
                        elif p.is_file():
                            abs_path = str(p.absolute())
                            try:
                                rel = str(p.relative_to(base_path))
                            except ValueError:
                                rel = ""
                            yield LocalFileHandle(p, abs_path, relative_path=rel)
                        elif p.is_dir():
                            # Mark regular directories as visited to avoid redundant scans
                            try:
                                visited_real_paths.add(p.resolve())
                            except (OSError, RuntimeError):
                                pass
                    except PermissionError:
                        logger.warning(f"Permission denied: {p}")
                        continue
                    except Exception as e:
                        logger.error(f"Error processing {p}: {e}")
                        continue
                        
            except PermissionError:
                logger.warning(f"Permission denied accessing directory: {current_root}")
                continue
            except Exception as e:
                logger.error(f"Error scanning directory {current_root}: {e}")
                continue

    def _should_exclude(self, path: Path, base_path: Path, patterns: List[str]) -> bool:
        """
        Check if a path should be excluded based on the provided patterns.
        """
        try:
            # Match against path relative to the source base
            rel_path = path.relative_to(base_path)
            path_str = str(rel_path)
        except ValueError:
            # Fallback if path is outside base_path (e.g. followed symlink)
            path_str = path.name

        for pattern in patterns:
            if fnmatch.fnmatch(path_str, pattern) or fnmatch.fnmatch(path.name, pattern):
                return True
        return False

    def delete(self, file_handle: FileHandle) -> None:
        """
        Delete the file from the local filesystem.
        """
        try:
            path = Path(file_handle.source_path)
            if path.exists():
                path.unlink()
                logger.info(f"Deleted source file: {path}")
        except Exception as e:
            logger.error(f"Failed to delete {file_handle.source_path}: {e}")
            raise

    def test_connection(self) -> bool:
        """
        Test if the local path is accessible and is a directory.
        """
        try:
            source_path_str = self.config.get("path")
            if not source_path_str:
                return False
            p = Path(source_path_str).expanduser()
            return p.is_dir()
        except Exception:
            return False
