import logging
import os
import shutil
import sqlite3
from pathlib import Path
from typing import Dict, Any, Optional, Set

from archivist import db, hasher, classifier

logger = logging.getLogger(__name__)

def _find_next_suffix(dest_path: Path) -> int:
    """
    Find the next available version suffix number for a file path.

    For a path like 'main.py', checks for 'main.py.01', 'main.py.02', etc.
    Returns the first available number (starting from 1).
    """
    n = 1
    while True:
        candidate = dest_path.parent / f"{dest_path.name}.{n:02d}"
        if not candidate.exists():
            return n
        n += 1

def ingest_file(
    conn: sqlite3.Connection,
    source_file_path: Path,
    config: Dict[str, Any],
    source_name: str,
    run_id: int,
    dry_run: bool = False,
    relative_path: str = ""
) -> bool:
    """
    Ingest a single file into the repository using an atomic copy-hash-verify-record loop.

    Args:
        conn: SQLite database connection.
        source_file_path: Path to the source file to ingest.
        config: Configuration dictionary.
        source_name: Name of the source.
        run_id: ID of the current ingest run (for logging and future use).
        dry_run: If True, only simulate the ingestion process.
        relative_path: Path relative to source root (used by 'preserve' layout).

    Returns:
        bool: True if ingestion was successful (including if it was a duplicate),
              False otherwise.
    """
    try:
        # 1. Stream SHA-256 of the source file
        source_sha256 = hasher.compute_sha256(source_file_path)

        # Get source file stats
        source_stat = source_file_path.stat()
        size_bytes = source_stat.st_size
        file_mtime = source_stat.st_mtime
        file_ctime = source_stat.st_ctime
        abs_source_path = str(source_file_path.absolute())

        # 2. Check database for existing SHA-256 (Content-based deduplication)
        existing_record = db.get_file_by_hash(conn, source_sha256)

        if existing_record:
            # If this specific source file is already recorded as the canonical copy, we're done (idempotency)
            if (existing_record["source_name"] == source_name and
                existing_record["source_path"] == abs_source_path):
                logger.debug(f"File already in database as canonical: {source_file_path}")
                return True

            logger.info(f"Duplicate content found for '{source_file_path}' (SHA-256: {source_sha256})")

            if dry_run:
                logger.info(f"[DRY-RUN] Would record duplicate: {source_file_path}")
                return True

            # Record the duplicate entry in the database.
            duplicate_record_sha256 = f"dup:{source_sha256}:{source_name}:{abs_source_path}"

            import mimetypes
            mime_type, _ = mimetypes.guess_type(source_file_path)

            file_data = {
                "sha256": duplicate_record_sha256,
                "repo_path": existing_record["repo_path"], # Reference the existing canonical file
                "original_name": source_file_path.name,
                "size_bytes": size_bytes,
                "mime_type": mime_type,
                "source_name": source_name,
                "source_path": abs_source_path,
                "source_relative_path": relative_path,
                "file_mtime": file_mtime,
                "file_ctime": file_ctime,
                "is_duplicate": 1,
                "duplicate_of": source_sha256
            }

            try:
                db.add_file_record(conn, file_data)
                return True
            except sqlite3.IntegrityError:
                # This might happen if we already recorded this duplicate in a previous run
                return True
            except Exception as e:
                logger.error(f"Failed to record duplicate in database: {e}")
                return False

        # 3. Classify the file to determine destination repo_path
        layout = config.get("ingest", {}).get("layout", "preserve")
        year_file_types = set(config.get("ingest", {}).get("year_file_types", ["jpg", "jpeg"]))
        rel_repo_path = classifier.classify_file(
            source_file_path, layout, relative_path=relative_path, year_file_types=year_file_types
        )

        # Determine full destination path
        repo_root_str = config.get("repository", {}).get("root", "~/Archive")
        repo_root = Path(repo_root_str).expanduser()
        dest_dir = repo_root / rel_repo_path
        dest_path = dest_dir / source_file_path.name

        # 4. Handle filename collisions based on layout strategy
        if dest_path.exists():
            if layout == "preserve":
                # In preserve mode: mtime-based versioning with .01, .02 suffixes
                # The file with the newest mtime always occupies the canonical path
                dest_path = _handle_preserve_collision(
                    conn, dest_path, repo_root, source_file_path, source_stat, dry_run
                )
            else:
                # Legacy behavior: append _1, _2, etc. to filename stem
                n = 1
                name_stem = source_file_path.stem
                suffix = source_file_path.suffix
                while dest_path.exists():
                    dest_path = dest_dir / f"{name_stem}_{n}{suffix}"
                    n += 1

        if dry_run:
            logger.info(f"[DRY-RUN] Would ingest '{source_file_path}' to '{dest_path}'")
            return True

        # 5. Copy the file to its destination in the repository
        dest_dir.mkdir(parents=True, exist_ok=True)
        # shutil.copy2 preserves metadata including mtime/atime
        shutil.copy2(source_file_path, dest_path)

        # 6. Verify the copy by hashing the destination and comparing to the source hash
        dest_sha256 = hasher.compute_sha256(dest_path)
        if dest_sha256 != source_sha256:
            logger.error(f"Verification failed for '{dest_path}': Hash mismatch! (Source: {source_sha256}, Dest: {dest_sha256})")
            # Cleanup partial/corrupt file
            if dest_path.exists():
                dest_path.unlink()
            return False

        # 7. Record the file in the database
        import mimetypes
        mime_type, _ = mimetypes.guess_type(source_file_path)

        repo_path_str = str(dest_path.relative_to(repo_root))

        file_data = {
            "sha256": source_sha256,
            "repo_path": repo_path_str,
            "original_name": source_file_path.name,
            "size_bytes": size_bytes,
            "mime_type": mime_type,
            "source_name": source_name,
            "source_path": abs_source_path,
            "source_relative_path": relative_path,
            "file_mtime": file_mtime,
            "file_ctime": file_ctime,
            "is_duplicate": 0,
            "duplicate_of": None
        }

        try:
            db.add_file_record(conn, file_data)
        except Exception as e:
            logger.error(f"Failed to record file in database: {e}")
            # Cleanup destination file if DB record fails to maintain atomicity
            if dest_path.exists():
                dest_path.unlink()
            return False

        return True

    except Exception as e:
        logger.error(f"Error during ingestion of '{source_file_path}': {e}")
        return False


def _handle_preserve_collision(
    conn: sqlite3.Connection,
    dest_path: Path,
    repo_root: Path,
    source_file_path: Path,
    source_stat: Any,
    dry_run: bool
) -> Path:
    """
    Handle a file collision in preserve mode.

    In preserve mode, the file with the most recent mtime occupies the canonical path.
    Older versions are archived with .01, .02, etc. suffixes.

    Args:
        conn: Database connection.
        dest_path: The canonical destination path.
        repo_root: Repository root path.
        source_file_path: Path to the incoming source file.
        source_stat: stat result for the source file.
        dry_run: If True, only simulate.

    Returns:
        The final destination path for the incoming file.
    """
    incoming_mtime = source_stat.st_mtime
    incoming_name = source_file_path.name
    rel_dest = str(dest_path.relative_to(repo_root))

    # Check if there's a DB record for the existing file at this path
    existing_record = db.get_file_by_repo_path(conn, rel_dest)

    if existing_record:
        existing_mtime = existing_record["file_mtime"]

        if incoming_mtime > existing_mtime:
            # Incoming file is NEWER — it gets the canonical path
            # Rename existing file to .01 suffix (or next available)
            suffix_num = _find_next_suffix(dest_path)
            new_existing_path = dest_path.parent / f"{dest_path.name}.{suffix_num:02d}"

            if not dry_run:
                os.rename(dest_path, new_existing_path)
                # Update the DB record to reflect the new path
                new_rel_path = str(new_existing_path.relative_to(repo_root))
                db.update_repo_path(conn, rel_dest, new_rel_path)

            logger.info(f"Collision at '{dest_path.name}': incoming file is newer. "
                       f"Moved existing to '{new_existing_path.name}'")

            # Incoming file goes to canonical path
            return dest_path
        else:
            # Incoming file is OLDER (or same mtime) — it gets a suffix
            suffix_num = _find_next_suffix(dest_path)
            suffix_path = dest_path.parent / f"{incoming_name}.{suffix_num:02d}"

            logger.info(f"Collision at '{dest_path.name}': incoming file is older. "
                       f"Storing incoming as '{suffix_path.name}'")

            return suffix_path
    else:
        # No DB record for the existing file (orphan/manually placed).
        # Use next available suffix for the incoming file.
        suffix_num = _find_next_suffix(dest_path)
        suffix_path = dest_path.parent / f"{incoming_name}.{suffix_num:02d}"

        logger.info(f"Collision at '{dest_path.name}': no DB record for existing file. "
                   f"Storing incoming as '{suffix_path.name}'")

        return suffix_path