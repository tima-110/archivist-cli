import logging
import shutil
import sqlite3
from pathlib import Path
from typing import Dict, Any, Optional

from archivist import db, hasher, classifier

logger = logging.getLogger(__name__)

def ingest_file(
    conn: sqlite3.Connection,
    source_file_path: Path,
    config: Dict[str, Any],
    source_name: str,
    run_id: int,
    dry_run: bool = False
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
            # To satisfy the UNIQUE constraint on the 'sha256' column while still 
            # recording every duplicate source file occurrence, we use a unique 
            # identifier for the duplicate's sha256 column and set duplicate_of.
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
                # but it wasn't caught by the idempotency check (e.g. different run_id if it was part of it)
                return True
            except Exception as e:
                logger.error(f"Failed to record duplicate in database: {e}")
                return False

        # 3. Classify the file to determine destination repo_path
        layout = config.get("ingest", {}).get("layout", "type_year")
        rel_repo_path = classifier.classify_file(source_file_path, layout)
        
        # Determine full destination path
        repo_root_str = config.get("repository", {}).get("root", "~/Archive")
        repo_root = Path(repo_root_str).expanduser()
        dest_dir = repo_root / rel_repo_path
        dest_path = dest_dir / source_file_path.name
        
        # Handle filename collisions (same name, DIFFERENT content)
        # If a file with the same name already exists, append _n until unique.
        if dest_path.exists():
            n = 1
            name_stem = source_file_path.stem
            suffix = source_file_path.suffix
            while dest_path.exists():
                dest_path = dest_dir / f"{name_stem}_{n}{suffix}"
                n += 1
        
        if dry_run:
            logger.info(f"[DRY-RUN] Would ingest '{source_file_path}' to '{dest_path}'")
            return True

        # 4. Copy the file to its destination in the repository
        dest_dir.mkdir(parents=True, exist_ok=True)
        # shutil.copy2 preserves metadata including mtime/atime
        shutil.copy2(source_file_path, dest_path)
        
        # 5. Verify the copy by hashing the destination and comparing to the source hash
        dest_sha256 = hasher.compute_sha256(dest_path)
        if dest_sha256 != source_sha256:
            logger.error(f"Verification failed for '{dest_path}': Hash mismatch! (Source: {source_sha256}, Dest: {dest_sha256})")
            # Cleanup partial/corrupt file
            if dest_path.exists():
                dest_path.unlink()
            return False
            
        # 6. Record the file in the database
        import mimetypes
        mime_type, _ = mimetypes.guess_type(source_file_path)
        
        file_data = {
            "sha256": source_sha256,
            "repo_path": str(dest_path.relative_to(repo_root)),
            "original_name": source_file_path.name,
            "size_bytes": size_bytes,
            "mime_type": mime_type,
            "source_name": source_name,
            "source_path": abs_source_path,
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
        # We don't necessarily know if a file was partially copied here, 
        # but the specific steps above handle cleanup for their own failures.
        return False
