import pytest
import sqlite3
import logging
from pathlib import Path
from unittest.mock import MagicMock
from archivist import config as config_lib
from archivist import init as init_lib

@pytest.fixture
def mock_save_config(monkeypatch):
    """Mock save_config because tomli-w is not available in the environment."""
    mock = MagicMock()
    monkeypatch.setattr(config_lib, "save_config", mock)
    return mock

def test_init_repair_missing_db(tmp_path, monkeypatch, mock_save_config):
    # Setup partial repository
    mock_user_config = tmp_path / "user_config.toml"
    monkeypatch.setattr(config_lib, "DEFAULT_USER_CONFIG_PATH", mock_user_config)
    
    target_repo = tmp_path / "repair_repo"
    dot_archivist = target_repo / ".archivist"
    dot_archivist.mkdir(parents=True)
    
    config_file = dot_archivist / "config.toml"
    config_file.touch()
    
    log_file = dot_archivist / "archivist.log"
    log_file.touch()
    
    db_path = dot_archivist / "archivist.db"
    assert not db_path.exists()
    
    # Run initialization (repair)
    init_lib.initialize_repository(target_repo)
    
    # Verify DB was created
    assert db_path.exists()
    conn = sqlite3.connect(db_path)
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='files'")
    assert cursor.fetchone() is not None
    conn.close()
    
    # Verify existing files still there
    assert config_file.exists()
    assert log_file.exists()

def test_init_repair_missing_config(tmp_path, monkeypatch, mock_save_config):
    # Setup partial repository
    mock_user_config = tmp_path / "user_config.toml"
    monkeypatch.setattr(config_lib, "DEFAULT_USER_CONFIG_PATH", mock_user_config)
    
    target_repo = tmp_path / "repair_repo_config"
    dot_archivist = target_repo / ".archivist"
    dot_archivist.mkdir(parents=True)
    
    db_path = dot_archivist / "archivist.db"
    db_path.touch()
    
    log_file = dot_archivist / "archivist.log"
    log_file.touch()
    
    config_file = dot_archivist / "config.toml"
    assert not config_file.exists()
    
    # Run initialization (repair)
    init_lib.initialize_repository(target_repo)
    
    # Verify save_config was called (for config.toml and global config)
    assert mock_save_config.called
    # Check that it was called with repo config path
    repo_config_called = any(call[0][1] == config_file for call in mock_save_config.call_args_list)
    assert repo_config_called

def test_init_repair_missing_log(tmp_path, monkeypatch, mock_save_config):
    # Setup partial repository
    mock_user_config = tmp_path / "user_config.toml"
    monkeypatch.setattr(config_lib, "DEFAULT_USER_CONFIG_PATH", mock_user_config)
    
    target_repo = tmp_path / "repair_repo_log"
    dot_archivist = target_repo / ".archivist"
    dot_archivist.mkdir(parents=True)
    
    db_path = dot_archivist / "archivist.db"
    db_path.touch()
    
    config_file = dot_archivist / "config.toml"
    config_file.touch()
    
    log_file = dot_archivist / "archivist.log"
    assert not log_file.exists()
    
    # Run initialization (repair)
    init_lib.initialize_repository(target_repo)
    
    # Verify log file was created
    assert log_file.exists()

def test_init_idempotency_complete(tmp_path, monkeypatch, mock_save_config):
    # Setup complete repository
    mock_user_config = tmp_path / "user_config.toml"
    monkeypatch.setattr(config_lib, "DEFAULT_USER_CONFIG_PATH", mock_user_config)
    
    target_repo = tmp_path / "idempotent_repo"
    
    # First init
    init_lib.initialize_repository(target_repo)
    
    # Record modification times
    dot_archivist = target_repo / ".archivist"
    db_path = dot_archivist / "archivist.db"
    
    # Second init
    init_lib.initialize_repository(target_repo)
    
    # Verify DB still has tables
    conn = sqlite3.connect(db_path)
    cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='files'")
    assert cursor.fetchone() is not None
    conn.close()

def test_logging_setup(tmp_path, monkeypatch, mock_save_config):
    mock_user_config = tmp_path / "user_config.toml"
    monkeypatch.setattr(config_lib, "DEFAULT_USER_CONFIG_PATH", mock_user_config)
    
    target_repo = tmp_path / "logging_repo"
    log_path = target_repo / ".archivist" / "archivist.log"
    
    # Run initialization
    init_lib.initialize_repository(target_repo)
    
    # Verify a FileHandler was added for this log file
    root_logger = logging.getLogger()
    found_handler = False
    for handler in root_logger.handlers:
        if isinstance(handler, logging.FileHandler):
            if Path(handler.baseFilename).resolve() == log_path.resolve():
                found_handler = True
                break
    assert found_handler

from typer.testing import CliRunner
from archivist.main import app

runner = CliRunner()

@pytest.fixture
def mock_user_config_main(tmp_path, monkeypatch):
    user_config_dir = tmp_path / "user_config_main"
    user_config_dir.mkdir()
    config_path = user_config_dir / "config.toml"
    monkeypatch.setattr(config_lib, "DEFAULT_USER_CONFIG_PATH", config_path)
    monkeypatch.setattr(config_lib, "USER_CONFIG_DIR", user_config_dir)
    return config_path

def test_init_command_existing_repo_confirm(tmp_path, mock_user_config_main):
    repo_path = tmp_path / "existing_repo"
    repo_path.mkdir()
    (repo_path / ".archivist").mkdir()
    (repo_path / ".archivist" / "config.toml").touch()
    (repo_path / ".archivist" / "archivist.db").touch()
    (repo_path / ".archivist" / "archivist.log").touch()
    
    # Inputs:
    # 1. Repository root: [Enter] (default: repo_path)
    # 2. Re-verify? y
    # 3. Organization layout: [Enter]
    # 4. Standard exclusions: [Enter]
    inputs = f"\ny\n\n\n"
    
    result = runner.invoke(app, ["init", str(repo_path)], input=inputs)
    assert result.exit_code == 0
    assert "Repository already exists" in result.stdout
    assert "Success!" in result.stdout

def test_init_command_partial_repo_repair(tmp_path, mock_user_config_main):
    repo_path = tmp_path / "partial_repo"
    repo_path.mkdir()
    (repo_path / ".archivist").mkdir()
    # Missing config and db
    (repo_path / ".archivist" / "archivist.log").touch()
    
    # Inputs:
    # 1. Repository root: [Enter]
    # 2. Repair? y
    # 3. Organization layout: [Enter]
    # 4. Standard exclusions: [Enter]
    inputs = f"\ny\n\n\n"
    
    result = runner.invoke(app, ["init", str(repo_path)], input=inputs)
    assert result.exit_code == 0
    assert "Partial repository found" in result.stdout
    assert "Missing files: archivist.db, config.toml" in result.stdout
    assert "Success!" in result.stdout
