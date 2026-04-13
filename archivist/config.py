import tomllib
import logging
import stat
import platformdirs
from pathlib import Path
from typing import Dict, Any, Optional

try:
    import tomli_w
except ImportError:
    tomli_w = None

logger = logging.getLogger(__name__)

# Platform-agnostic paths for user configuration and secrets
USER_CONFIG_DIR = Path(platformdirs.user_config_dir("archivist", "archivist"))
DEFAULT_USER_CONFIG_PATH = USER_CONFIG_DIR / "config.toml"
DEFAULT_SECRETS_PATH = USER_CONFIG_DIR / "secrets.toml"

VALID_LAYOUTS = ["preserve", "type_year", "year_type", "year_month", "flat"]

DEFAULT_EXCLUSIONS = [
    "**/.*",
    "**/node_modules/**",
    "**/__pycache__/**",
    "**/.git/**",
    "**/.DS_Store",
    "**/*.tmp",
    "**/thumbs.db",
    "**/desktop.ini"
]

# Search order for "current" or "local" config files
LOCAL_CONFIG_PATHS = [
    Path("./.archivist/config.toml"),
    Path("./archivist.toml"),
]

def validate_config(config: Dict[str, Any]) -> bool:
    """
    Validate the configuration against the required schema.
    Returns True if valid, False otherwise.
    """
    # Required sections
    required_sections = ["repository", "ingest", "exclusions"]
    for section in required_sections:
        if section not in config:
            logger.error(f"Missing required section: '{section}'")
            return False

    # repository section
    repo = config["repository"]
    if not isinstance(repo, dict):
        logger.error("Section 'repository' must be a table")
        return False
    
    if "root" not in repo:
        logger.error("Section 'repository' missing required field: 'root'")
        return False

    # ingest section
    ingest = config["ingest"]
    if not isinstance(ingest, dict):
        logger.error("Section 'ingest' must be a table")
        return False
    if "layout" not in ingest:
        logger.error("Section 'ingest' missing 'layout'")
        return False
    
    valid_layouts = ["preserve", "type_year", "year_type", "year_month", "flat"]
    if ingest["layout"] not in valid_layouts:
        logger.error(f"Invalid layout '{ingest['layout']}'. Must be one of: {valid_layouts}")
        return False

    # exclusions section
    exclusions = config["exclusions"]
    if not isinstance(exclusions, dict):
        logger.error("Section 'exclusions' must be a table")
        return False
    if "patterns" not in exclusions or not isinstance(exclusions["patterns"], list):
        logger.error("Section 'exclusions' missing 'patterns' list")
        return False

    # sources section (optional)
    if "sources" in config:
        sources_cfg = config["sources"]
        if not isinstance(sources_cfg, dict):
            logger.error("Section 'sources' must be a table")
            return False
        if "source" in sources_cfg:
            if not isinstance(sources_cfg["source"], list):
                logger.error("Section 'sources.source' must be a list of sources")
                return False
            
            for i, source in enumerate(sources_cfg["source"]):
                if not isinstance(source, dict):
                    logger.error(f"Source at index {i} must be a table")
                    return False
                if "name" not in source or "type" not in source:
                    logger.error(f"Source at index {i} missing 'name' or 'type'")
                    return False
                
                valid_types = ["local", "gdrive", "dropbox", "icloud", "ftp", "archive"]
                if source["type"] not in valid_types:
                    logger.error(f"Invalid source type '{source['type']}' at index {i}")
                    return False

    return True

def load_config(config_path: Optional[Path] = None) -> Dict[str, Any]:
    """
    Load configuration with a multi-level resolution strategy:
    1. Load user-level config (~/.config/archivist/config.toml or equivalent)
    2. Load repo-level or local config (config_path or discovery)
    3. Merge secrets from user-level secrets.toml
    """
    config_data: Dict[str, Any] = {}
    config_loaded = False
    
    # --- Level 1: User-level config ---
    if DEFAULT_USER_CONFIG_PATH.exists():
        try:
            with open(DEFAULT_USER_CONFIG_PATH, "rb") as f:
                config_data.update(tomllib.load(f))
                config_loaded = True
        except Exception as e:
            logger.warning(f"Failed to load user config from {DEFAULT_USER_CONFIG_PATH}: {e}")

    # --- Level 2: Repo-level / Local config ---
    paths_to_check = []
    if config_path:
        paths_to_check.append(Path(config_path))
    else:
        # Check local discovery paths FIRST (local context wins)
        paths_to_check.extend(LOCAL_CONFIG_PATHS)
        
        # Then check for active_repository in user config
        active_repo = config_data.get("active_repository")
        if active_repo:
            paths_to_check.append(Path(active_repo).expanduser() / ".archivist" / "config.toml")

    repo_config: Dict[str, Any] = {}
    loaded_repo_path: Optional[Path] = None

    for path in paths_to_check:
        if path.exists():
            try:
                with open(path, "rb") as f:
                    repo_config = tomllib.load(f)
                    loaded_repo_path = path.resolve()
                    config_loaded = True
                    break
            except Exception as e:
                logger.error(f"Failed to load repo config from {path}: {e}")
                continue

    if not config_loaded:
        raise FileNotFoundError(f"No configuration file found. Checked: {paths_to_check + [DEFAULT_USER_CONFIG_PATH]}")

    # Merge repo config into user config
    if repo_config:
        for section in ["repository", "ingest", "exclusions", "sources"]:
            if section in repo_config:
                if section in config_data and isinstance(config_data[section], dict) and isinstance(repo_config[section], dict):
                    config_data[section].update(repo_config[section])
                else:
                    config_data[section] = repo_config[section]

    # --- Post-processing: Resolve Paths ---
    if "repository" not in config_data:
        config_data["repository"] = {}

    # Infer root if missing but we found a repo config
    if "root" not in config_data["repository"] and loaded_repo_path:
        # If we found it in .archivist/config.toml, root is parent of parent
        if loaded_repo_path.parent.name == ".archivist":
            config_data["repository"]["root"] = str(loaded_repo_path.parent.parent)
        # If we found it in ./archivist.toml, root is parent
        else:
            config_data["repository"]["root"] = str(loaded_repo_path.parent)

    repo_root = config_data["repository"].get("root")
    if repo_root:
        repo_root_path = Path(repo_root).expanduser().resolve()
        config_data["repository"]["root"] = str(repo_root_path)
        
        # Default db_path and log_path if not specified, keeping them inside the repo
        dot_archivist = repo_root_path / ".archivist"
        if "db_path" not in config_data["repository"]:
            config_data["repository"]["db_path"] = str(dot_archivist / "archivist.db")
        if "log_path" not in config_data["repository"]:
            config_data["repository"]["log_path"] = str(dot_archivist / "archivist.log")

    # --- Level 3: Secrets ---
    secrets_file_cfg = config_data.get("secrets_file", {})
    if isinstance(secrets_file_cfg, dict) and "path" in secrets_file_cfg:
        secrets_path = Path(secrets_file_cfg["path"]).expanduser()
    else:
        secrets_path = DEFAULT_SECRETS_PATH

    config_data["secrets"] = {}
    if secrets_path.exists():
        try:
            mode = secrets_path.stat().st_mode
            if mode & (stat.S_IRGRP | stat.S_IWGRP | stat.S_IXGRP | 
                      stat.S_IROTH | stat.S_IWOTH | stat.S_IXOTH):
                logger.warning(
                    f"Secrets file '{secrets_path}' is insecure! "
                    f"Permissions should be restricted (e.g., chmod 600)."
                )
            
            with open(secrets_path, "rb") as f:
                secrets_data = tomllib.load(f)
                config_data["secrets"] = secrets_data
        except Exception as e:
            logger.error(f"Error reading secrets file {secrets_path}: {e}")
    
    return config_data

def save_config(config: Dict[str, Any], config_path: Path) -> None:
    """
    Save configuration to the specified path.
    The 'secrets' key is excluded from saving to keep credentials separate.
    """
    if tomli_w is None:
        raise ImportError("tomli-w is required for saving configuration")

    # Don't save the 'secrets' section back to the main config file
    config_to_save = {k: v for k, v in config.items() if k != "secrets"}
    
    config_path = Path(config_path)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(config_path, "wb") as f:
        tomli_w.dump(config_to_save, f)

def set_active_repository(repo_path: Path) -> None:
    """
    Update the user's global configuration to record the new repository's path
    as the active_repository.
    """
    repo_path = Path(repo_path).resolve()
    
    user_config: Dict[str, Any] = {}
    if DEFAULT_USER_CONFIG_PATH.exists():
        try:
            with open(DEFAULT_USER_CONFIG_PATH, "rb") as f:
                user_config = tomllib.load(f)
        except Exception as e:
            logger.warning(f"Failed to load existing user config at {DEFAULT_USER_CONFIG_PATH}: {e}")

    user_config["active_repository"] = str(repo_path)
    
    save_config(user_config, DEFAULT_USER_CONFIG_PATH)
