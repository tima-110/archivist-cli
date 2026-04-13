import pytest
import logging
from pathlib import Path
from unittest.mock import MagicMock, patch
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

@pytest.fixture
def temp_config_file(tmp_path):
    config_path = tmp_path / "config.toml"
    content = """
[repository]
root = "/tmp/archivist"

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

def test_validate_config_repo_missing_root(base_config_dict):
    config = base_config_dict.copy()
    del config["repository"]["root"]
    assert validate_config(config) is False

def test_validate_config_repo_optional_fields(base_config_dict):
    config = base_config_dict.copy()
    del config["repository"]["db_path"]
    del config["repository"]["log_path"]
    assert validate_config(config) is True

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

def test_validate_config_preserve_layout(base_config_dict):
    config = base_config_dict.copy()
    config["ingest"]["layout"] = "preserve"
    assert validate_config(config) is True

def test_validate_config_valid_sources(base_config_dict):
    config = base_config_dict.copy()
    config["sources"] = {
        "source": [
            {"name": "local_data", "type": "local"},
            {"name": "my_drive", "type": "gdrive"}
        ]
    }
    assert validate_config(config) is True

def test_load_config_basic(temp_config_file, monkeypatch, tmp_path):
    # Mock platformdirs paths
    user_config_dir = tmp_path / "user_config"
    user_config_dir.mkdir()
    monkeypatch.setattr("archivist.config.DEFAULT_USER_CONFIG_PATH", user_config_dir / "config.toml")
    monkeypatch.setattr("archivist.config.DEFAULT_SECRETS_PATH", user_config_dir / "secrets.toml")
    
    config = load_config(temp_config_file)
    expected_root = str(Path("/tmp/archivist").resolve())
    assert config["repository"]["root"] == expected_root
    # Verify automatic path resolution
    assert config["repository"]["db_path"] == str(Path(expected_root) / ".archivist" / "archivist.db")
    assert config["repository"]["log_path"] == str(Path(expected_root) / ".archivist" / "archivist.log")
    assert "secrets" in config
    assert config["secrets"] == {}

def test_load_config_with_secrets(temp_config_file, temp_secrets_file, monkeypatch, tmp_path):
    user_config_dir = tmp_path / "user_config"
    user_config_dir.mkdir(exist_ok=True)
    monkeypatch.setattr("archivist.config.DEFAULT_USER_CONFIG_PATH", user_config_dir / "config.toml")
    monkeypatch.setattr("archivist.config.DEFAULT_SECRETS_PATH", temp_secrets_file)
    
    config = load_config(temp_config_file)
    assert config["secrets"]["api_key"] == "supersecret"
    assert config["secrets"]["access_token"] == "token123"

def test_load_config_multi_level(tmp_path, monkeypatch):
    user_dir = tmp_path / "user"
    user_dir.mkdir()
    user_config_path = user_dir / "config.toml"
    user_config_path.write_text('active_repository = "~/myrepo"')
    
    repo_dir = tmp_path / "myrepo"
    repo_dot_archivist = repo_dir / ".archivist"
    repo_dot_archivist.mkdir(parents=True)
    repo_config_path = repo_dot_archivist / "config.toml"
    repo_config_path.write_text('''
[repository]
root = "~/myrepo"
[ingest]
layout = "year_month"
[exclusions]
patterns = ["*.iso"]
''')
    
    def mock_expanduser(path_obj):
        path_str = str(path_obj)
        if path_str == "~/myrepo":
            return repo_dir
        return path_obj

    monkeypatch.setattr("archivist.config.DEFAULT_USER_CONFIG_PATH", user_config_path)
    monkeypatch.setattr("archivist.config.DEFAULT_SECRETS_PATH", user_dir / "secrets.toml")
    
    with patch.object(Path, "expanduser", autospec=True, side_effect=mock_expanduser):
        config = load_config()
        
    assert config["active_repository"] == "~/myrepo"
    assert config["ingest"]["layout"] == "year_month"
    assert config["exclusions"]["patterns"] == ["*.iso"]
    assert config["repository"]["root"] == str(repo_dir)

def test_load_config_secrets_permission_warning(temp_config_file, temp_secrets_file, caplog, monkeypatch, tmp_path):
    user_config_dir = tmp_path / "user_config"
    user_config_dir.mkdir(exist_ok=True)
    monkeypatch.setattr("archivist.config.DEFAULT_USER_CONFIG_PATH", user_config_dir / "config.toml")
    monkeypatch.setattr("archivist.config.DEFAULT_SECRETS_PATH", temp_secrets_file)
    
    # Case 1: Unsafe permissions - warning should be logged
    temp_secrets_file.chmod(0o644)
    with caplog.at_level(logging.WARNING):
        load_config(temp_config_file)
    assert "is insecure!" in caplog.text
    
    caplog.clear()
    
    # Case 2: Safe permissions (0o600) - no warning should be logged
    temp_secrets_file.chmod(0o600)
    with caplog.at_level(logging.WARNING):
        load_config(temp_config_file)
    assert "is insecure!" not in caplog.text

def test_load_config_not_found(monkeypatch, tmp_path):
    user_config_dir = tmp_path / "user_config"
    user_config_dir.mkdir()
    monkeypatch.setattr("archivist.config.DEFAULT_USER_CONFIG_PATH", user_config_dir / "config.toml")
    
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
