import tomllib
import logging
import stat
from pathlib import Path
from typing import Dict, Any, Optional

try:
    import tomli_w
except ImportError:
    # This might happen if the environment is not fully set up yet
    # but we are expected to use it in save_config.
    tomli_w = None

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATHS = [
    Path("./archivist.toml"),
    Path("~/.config/archivist/config.toml").expanduser(),
]

DEFAULT_SECRETS_PATH = Path("~/.config/archivist/secrets.toml").expanduser()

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
    for field in ["root", "db_path", "log_path"]:
        if field not in repo:
            logger.error(f"Section 'repository' missing required field: '{field}'")
            return False

    # ingest section
    ingest = config["ingest"]
    if not isinstance(ingest, dict):
        logger.error("Section 'ingest' must be a table")
        return False
    if "layout" not in ingest:
        logger.error("Section 'ingest' missing 'layout'")
        return False
    
    valid_layouts = ["type_year", "year_type", "year_month", "flat"]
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
    Load configuration from a specified path or default locations.
    Merges secrets from the secrets file into a 'secrets' key.
    """
    if config_path:
        paths_to_check = [Path(config_path)]
    else:
        paths_to_check = DEFAULT_CONFIG_PATHS

    loaded_path = None
    config_data: Dict[str, Any] = {}

    for path in paths_to_check:
        if path.exists():
            try:
                with open(path, "rb") as f:
                    config_data = tomllib.load(f)
                    loaded_path = path
                    break
            except Exception as e:
                logger.error(f"Failed to load config from {path}: {e}")
                raise

    if not loaded_path:
        raise FileNotFoundError(f"No configuration file found in {paths_to_check}")

    # Determine secrets path
    secrets_file_cfg = config_data.get("secrets_file", {})
    if isinstance(secrets_file_cfg, dict) and "path" in secrets_file_cfg:
        secrets_path = Path(secrets_file_cfg["path"]).expanduser()
    else:
        secrets_path = DEFAULT_SECRETS_PATH

    # Load and merge secrets
    config_data["secrets"] = {}
    if secrets_path.exists():
        # Check permissions - warn if world-readable
        try:
            mode = secrets_path.stat().st_mode
            if mode & (stat.S_IRGRP | stat.S_IWGRP | stat.S_IXGRP | 
                      stat.S_IROTH | stat.S_IWOTH | stat.S_IXOTH):
                logger.warning(
                    f"Secrets file '{secrets_path}' is world-readable or group-readable! "
                    f"Permissions should be restricted (e.g., chmod 600)."
                )
            
            with open(secrets_path, "rb") as f:
                secrets_data = tomllib.load(f)
                config_data["secrets"] = secrets_data
        except Exception as e:
            logger.error(f"Error reading secrets file {secrets_path}: {e}")
            # We don't necessarily want to crash if secrets fail to load, 
            # but we should definitely log it.
    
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
