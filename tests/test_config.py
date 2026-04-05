import pytest
import tomllib
import logging
from pathlib import Path
from unittest.mock import MagicMock
from archivist.config import validate_config, load_config, save_config

@pytest.fixture
def base_config_dict():
    return {
        "repository": {
            "root": "/tmp/archivist",
            "db_path": "/tmp/archivist/db.sqlite",
            "log_path": "/tmp/archivist/logs",
        },
        "ingest": {
            "layout": "type_year",
        },
        "exclusions": {
            "patterns": ["*.tmp", ".DS_Store"],
        },
    }

def dict_to_toml(d, indent=0):
    """Very simple dict to TOML converter for testing purposes."""
    lines = []
    for k, v in d.items():
        if isinstance(v, dict):
            lines.append(f"{'  ' * indent}[{k}]")
            for sk, sv in v.items():
                if isinstance(sv, str):
                    lines.append(f"{'  ' * (indent+1)}{sk} = \"{sv}\"")
                elif isinstance(sv, list):
                    items = ", ".join(f"\"{i}\"" for i in sv)
                    lines.append(f"{'  ' * (indent+1)}{sk} = [{items}]")
                else:
                    lines.append(f"{'  ' * (indent+1)}{sk} = {sv}")
        elif isinstance(v, str):
            lines.append(f"{'  ' * indent}{k} = \"{v}\"")
        elif isinstance(v, list):
            items = ", ".join(f"\"{i}\"" for i in v)
            lines.append(f"{'  ' * indent}{k} = [{items}]")
        else:
            lines.append(f"{'  ' * indent}{k} = {v}")
    return "\n".join(lines)

@pytest.fixture
def temp_config_file(tmp_path, base_config_dict):
    config_path = tmp_path / "config.toml"
    content = """
[repository]
root = "/tmp/archivist"
db_path = "/tmp/archivist/db.sqlite"
log_path = "/tmp/archivist/logs"

[ingest]
layout = "type_year"

[exclusions]
patterns = ["*.tmp", ".DS_Store"]
"""
    config_path.write_text(content)
    return config_path

@pytest.fixture
def temp_secrets_file(tmp_path):
    secrets_path = tmp_path / "secrets.toml"
    content = """
api_key = "supersecret"
access_token = "token123"
"""
    secrets_path.write_text(content)
    return secrets_path

def test_validate_config_valid(base_config_dict):
    assert validate_config(base_config_dict) is True

def test_validate_config_missing_sections():
    assert validate_config({}) is False
    assert validate_config({"repository": {}, "ingest": {}, "exclusions": {}}) is False

def test_validate_config_invalid_types():
    config = {
        "repository": "not a dict",
        "ingest": {"layout": "flat"},
        "exclusions": {"patterns": []}
    }
    assert validate_config(config) is False

def test_validate_config_repo_missing_fields(base_config_dict):
    config = base_config_dict.copy()
    del config["repository"]["root"]
    assert validate_config(config) is False

def test_validate_config_ingest_missing_layout(base_config_dict):
    config = base_config_dict.copy()
    del config["ingest"]["layout"]
    assert validate_config(config) is False

def test_validate_config_exclusions_missing_patterns(base_config_dict):
    config = base_config_dict.copy()
    del config["exclusions"]["patterns"]
    assert validate_config(config) is False

def test_validate_config_invalid_layout(base_config_dict):
    config = base_config_dict.copy()
    config["ingest"]["layout"] = "invalid_layout"
    assert validate_config(config) is False

def test_validate_config_invalid_exclusions(base_config_dict):
    config = base_config_dict.copy()
    config["exclusions"] = {"patterns": "not a list"}
    assert validate_config(config) is False

def test_validate_config_valid_sources(base_config_dict):
    config = base_config_dict.copy()
    config["sources"] = {
        "source": [
            {"name": "local_data", "type": "local"},
            {"name": "my_drive", "type": "gdrive"}
        ]
    }
    assert validate_config(config) is True

def test_validate_config_invalid_sources(base_config_dict):
    config = base_config_dict.copy()
    # Case 1: sources not a dict
    config["sources"] = "not a dict"
    assert validate_config(config) is False
    
    # Case 2: source not a list
    config["sources"] = {"source": "not a list"}
    assert validate_config(config) is False
    
    # Case 3: missing name or type
    config["sources"] = {"source": [{"name": "missing type"}]}
    assert validate_config(config) is False
    
    # Case 4: invalid type
    config["sources"] = {"source": [{"name": "bad type", "type": "unknown"}]}
    assert validate_config(config) is False

def test_load_config_basic(temp_config_file, base_config_dict, monkeypatch):
    # Mock DEFAULT_SECRETS_PATH so it doesn't load actual secrets
    monkeypatch.setattr("archivist.config.DEFAULT_SECRETS_PATH", Path("/tmp/nonexistent-secrets.toml"))
    
    config = load_config(temp_config_file)
    assert config["repository"]["root"] == base_config_dict["repository"]["root"]
    assert "secrets" in config
    assert config["secrets"] == {}

def test_load_config_with_secrets(temp_config_file, temp_secrets_file, base_config_dict, monkeypatch):
    # Mock DEFAULT_SECRETS_PATH to our temp secrets file
    monkeypatch.setattr("archivist.config.DEFAULT_SECRETS_PATH", temp_secrets_file)
    
    config = load_config(temp_config_file)
    assert config["secrets"]["api_key"] == "supersecret"
    assert config["secrets"]["access_token"] == "token123"

def test_load_config_custom_secrets_path(tmp_path, base_config_dict):
    custom_secrets_path = tmp_path / "my-custom-secrets.toml"
    content = 'custom_key = "custom_val"'
    custom_secrets_path.write_text(content)
    
    config_dict = base_config_dict.copy()
    config_dict["secrets_file"] = {"path": str(custom_secrets_path)}
    
    config_path = tmp_path / "config_custom_secrets.toml"
    # Manual TOML write for this simple case
    content = """
[repository]
root = "/tmp/archivist"
db_path = "/tmp/archivist/db.sqlite"
log_path = "/tmp/archivist/logs"

[ingest]
layout = "type_year"

[exclusions]
patterns = ["*.tmp", ".DS_Store"]

[secrets_file]
path = "{}"
""".format(str(custom_secrets_path))
    config_path.write_text(content)
        
    config = load_config(config_path)
    assert config["secrets"]["custom_key"] == "custom_val"

def test_load_config_secrets_permission_warning(temp_config_file, temp_secrets_file, caplog, monkeypatch):
    monkeypatch.setattr("archivist.config.DEFAULT_SECRETS_PATH", temp_secrets_file)
    
    # Case 1: Unsafe permissions - warning should be logged
    temp_secrets_file.chmod(0o644)
    with caplog.at_level(logging.WARNING):
        load_config(temp_config_file)
    assert "is world-readable or group-readable" in caplog.text
    
    caplog.clear()
    
    # Case 2: Safe permissions (0o600) - no warning should be logged
    temp_secrets_file.chmod(0o600)
    with caplog.at_level(logging.WARNING):
        load_config(temp_config_file)
    assert "is world-readable or group-readable" not in caplog.text

def test_load_config_not_found():
    with pytest.raises(FileNotFoundError):
        load_config(Path("/tmp/nonexistent-config-file.toml"))

def test_save_config(tmp_path, base_config_dict, monkeypatch):
    save_path = tmp_path / "saved_config.toml"
    config_with_secrets = base_config_dict.copy()
    config_with_secrets["secrets"] = {"should_not_be_saved": "true"}
    
    # Mock tomli_w and its dump function
    mock_tomli_w = MagicMock()
    monkeypatch.setattr("archivist.config.tomli_w", mock_tomli_w)
    
    save_config(config_with_secrets, save_path)
    
    # Verify tomli_w.dump was called
    assert mock_tomli_w.dump.called
    
    # Get the data that was passed to dump
    args, kwargs = mock_tomli_w.dump.call_args
    saved_data = args[0]
    
    assert "secrets" not in saved_data
    assert saved_data["repository"]["root"] == base_config_dict["repository"]["root"]
