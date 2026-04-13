import pytest
import sqlite3
import logging
from pathlib import Path
from unittest.mock import MagicMock, patch
from archivist import config as config_lib
from archivist import init as init_lib

@pytest.fixture
def mock_save_config(monkeypatch):
    """Mock save_config because tomli-w is not available in the environment."""
    mock = MagicMock()
    monkeypatch.setattr(config_lib, "save_config", mock)
    return mock

def test_initialize_repository_core(tmp_path, monkeypatch, mock_save_config):
    # Mock user config path to avoid modifying real user config
    mock_user_config = tmp_path / "user_config.toml"
    monkeypatch.setattr(config_lib, "DEFAULT_USER_CONFIG_PATH", mock_user_config)
    
    target_repo = tmp_path / "my_repo"
    
    # Run initialization
    init_lib.initialize_repository(target_repo)
    
    # 1. Verify .archivist directory exists
    dot_archivist = target_repo / ".archivist"
    assert dot_archivist.is_dir()
    
    # 2. Verify db exists and has tables
    db_path = dot_archivist / "archivist.db"
    assert db_path.exists()
    conn = sqlite3.connect(db_path)
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='files'")
    assert cursor.fetchone() is not None
    conn.close()
    
    # 3. Verify log file exists
    log_path = dot_archivist / "archivist.log"
    assert log_path.exists()
    
    # 4. Verify save_config was called for the repo config
    # The first call should be for the repository config
    repo_config_call = mock_save_config.call_args_list[0]
    repo_config_data = repo_config_call[0][0]
    repo_config_path = repo_config_call[0][1]
    
    assert repo_config_path == dot_archivist / "config.toml"
    assert repo_config_data["repository"]["root"] == str(target_repo.resolve())
    assert repo_config_data["ingest"]["layout"] == "preserve"
    assert repo_config_data["ingest"]["year_file_types"] == ["jpg", "jpeg"]
    
    # 5. Verify save_config was called for the global config
    global_config_call = mock_save_config.call_args_list[1]
    global_config_data = global_config_call[0][0]
    global_config_path = global_config_call[0][1]
    
    assert global_config_path == mock_user_config
    assert global_config_data["active_repository"] == str(target_repo.resolve())

def test_initialize_repository_idempotent(tmp_path, monkeypatch, mock_save_config):
    # Mock user config path
    mock_user_config = tmp_path / "user_config.toml"
    monkeypatch.setattr(config_lib, "DEFAULT_USER_CONFIG_PATH", mock_user_config)
    
    target_repo = tmp_path / "my_repo"
    
    # Run initialization twice
    init_lib.initialize_repository(target_repo)
    init_lib.initialize_repository(target_repo)
    
    # Should not crash
    assert (target_repo / ".archivist").is_dir()
    # save_config should have been called 4 times (2 per init)
    assert mock_save_config.call_count == 4

def test_initialize_repository_custom_params(tmp_path, monkeypatch, mock_save_config):
    # Mock user config path
    mock_user_config = tmp_path / "user_config.toml"
    monkeypatch.setattr(config_lib, "DEFAULT_USER_CONFIG_PATH", mock_user_config)
    
    target_repo = tmp_path / "my_repo"
    custom_patterns = ["*.tmp"]
    
    # Run initialization with custom params
    init_lib.initialize_repository(
        target_repo, 
        organization_layout="year_month",
        exclusion_patterns=custom_patterns
    )
    
    # Verify the first call (repo config) had the custom params
    repo_config_data = mock_save_config.call_args_list[0][0][0]
    assert repo_config_data["ingest"]["layout"] == "year_month"
    assert repo_config_data["exclusions"]["patterns"] == custom_patterns

def test_set_active_repository_existing_config(tmp_path, monkeypatch, mock_save_config):
    # Mock user config path
    mock_user_config = tmp_path / "user_config.toml"
    monkeypatch.setattr(config_lib, "DEFAULT_USER_CONFIG_PATH", mock_user_config)
    
    # Create an existing user config (binary for tomllib)
    # We can't easily write TOML without tomli_w, so we'll just mock it or write a simple one
    mock_user_config.write_bytes(b'existing_key = "value"\n')
    
    target_repo = Path("/some/other/repo")
    config_lib.set_active_repository(target_repo)
    
    assert mock_save_config.called
    saved_data = mock_save_config.call_args[0][0]
    assert saved_data["existing_key"] == "value"
    assert saved_data["active_repository"] == str(target_repo.resolve())
