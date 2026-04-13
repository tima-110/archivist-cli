import logging
from pathlib import Path
from typing import Dict, Any, Optional, List

from archivist import config as config_lib
from archivist import db as db_lib

logger = logging.getLogger(__name__)

def initialize_repository(
    target_path: Path,
    organization_layout: str = "preserve",
    exclusion_patterns: Optional[List[str]] = None
) -> None:
    """
    Initialize a new archivist repository at the target path.
    - Create the .archivist/ hidden folder.
    - Create the SQLite database with the required schema.
    - Create initial config.toml within .archivist/.
    - Create an empty archivist.log file.
    - Register the new repository globally as the active_repository.
    
    If the repository already exists, it repairs missing core files.
    """
    target_path = Path(target_path).resolve()
    dot_archivist = target_path / ".archivist"
    
    logger.info(f"Initializing repository at {target_path}")
    
    if organization_layout not in config_lib.VALID_LAYOUTS:
        raise ValueError(f"Invalid layout '{organization_layout}'. Must be one of: {config_lib.VALID_LAYOUTS}")
    
    # Create the repository folder if it doesn't exist
    if not target_path.exists():
        logger.info(f"Creating repository root: {target_path}")
        target_path.mkdir(parents=True, exist_ok=True)
    
    # Create the .archivist directory
    if not dot_archivist.exists():
        logger.info(f"Creating .archivist directory: {dot_archivist}")
        dot_archivist.mkdir(exist_ok=True)
    else:
        logger.info(f".archivist directory already exists at {dot_archivist}")
    
    # Initialize the database
    db_path = dot_archivist / "archivist.db"
    if not db_path.exists():
        logger.info(f"Initializing database: {db_path}")
        conn = db_lib.initialize_db(db_path)
        conn.close()
    else:
        logger.info(f"Database already exists: {db_path}")
    
    # Create initial config.toml
    repo_config_path = dot_archivist / "config.toml"
    if not repo_config_path.exists():
        logger.info(f"Creating initial config: {repo_config_path}")
        if exclusion_patterns is None:
            exclusion_patterns = config_lib.DEFAULT_EXCLUSIONS
            
        initial_config: Dict[str, Any] = {
            "repository": {
                "root": str(target_path),
                "db_path": str(db_path),
                "log_path": str(dot_archivist / "archivist.log")
            },
            "ingest": {
                "layout": organization_layout,
                "year_file_types": ["jpg", "jpeg"]
            },
            "exclusions": {
                "patterns": exclusion_patterns
            }
        }
        config_lib.save_config(initial_config, repo_config_path)
    else:
        logger.info(f"Config already exists: {repo_config_path}")
    
    # Create an empty archivist.log file
    log_path = dot_archivist / "archivist.log"
    if not log_path.exists():
        logger.info(f"Creating log file: {log_path}")
        log_path.touch(exist_ok=True)
    else:
        logger.info(f"Log file already exists: {log_path}")
    
    # Register the repository globally
    logger.info(f"Setting {target_path} as active repository")
    config_lib.set_active_repository(target_path)
    
    # Configure logging to write to the repository's log file
    setup_repo_logging(log_path)
    
    logger.info(f"Successfully initialized/verified repository at {target_path}")

def setup_repo_logging(log_path: Path) -> None:
    """Configure the root logger to also write to the repository log file."""
    root_logger = logging.getLogger()
    
    # Ensure root logger allows DEBUG messages to flow to handlers
    root_logger.setLevel(logging.DEBUG)
    
    # Ensure existing StreamHandlers (console) stay at INFO level
    for handler in root_logger.handlers:
        if isinstance(handler, logging.StreamHandler):
            if handler.level < logging.INFO:
                handler.setLevel(logging.INFO)
    
    # Check if we already have a FileHandler for this log path to avoid duplicates
    log_path = log_path.resolve()
    for handler in root_logger.handlers:
        if isinstance(handler, logging.FileHandler):
            try:
                if Path(handler.baseFilename).resolve() == log_path:
                    return
            except Exception:
                continue

    try:
        file_handler = logging.FileHandler(log_path)
        file_handler.setLevel(logging.DEBUG)
        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)
        logger.debug(f"Added file logging to {log_path}")
    except Exception as e:
        logger.error(f"Failed to setup file logging: {e}")
