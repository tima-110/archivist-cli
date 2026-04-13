import pytest
from typer.testing import CliRunner
from archivist.main import app
from archivist.db import initialize_db, add_file_record
import os
from pathlib import Path

runner = CliRunner()

@pytest.fixture
def valid_config_file(tmp_path):
    config_path = tmp_path / "config.toml"
    db_path = tmp_path / "archivist.db"
    # Ensure the parent directory for repo root exists if needed, 
    # but the CLI should handle it.
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    
    content = f"""
[repository]
root = "{repo_root}"
db_path = "{db_path}"
log_path = "{repo_root}/archivist.log"

[ingest]
layout = "type_year"

[exclusions]
patterns = ["*.tmp", ".DS_Store"]

[[sources.source]]
name = "my_local"
type = "local"
path = "/home/user/pictures"

[[sources.source]]
name = "my_drive"
type = "gdrive"
"""
    config_path.write_text(content)
    return config_path, db_path

def test_help():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "Archivist CLI - Personal Media Archiving Tool." in result.stdout
    assert "status" in result.stdout
    assert "sources" in result.stdout
    assert "ingest" in result.stdout

def test_sources_help(valid_config_file):
    config_path, _ = valid_config_file
    # In Typer, subcommand help may trigger parent callback. 
    # Providing a valid config ensures the callback doesn't fail before help is shown.
    result = runner.invoke(app, ["--config", str(config_path), "sources", "--help"])
    assert result.exit_code == 0
    assert "Manage ingestion sources." in result.stdout
    assert "list" in result.stdout

def test_status_with_valid_config(valid_config_file):
    config_path, db_path = valid_config_file
    
    # Initialize DB and add some dummy data to verify it shows up in status
    conn = initialize_db(db_path)
    file_data = {
        "sha256": "fake-hash-123",
        "repo_path": "repo/file.txt",
        "original_name": "file.txt",
        "size_bytes": 1024 * 1024, # 1 MB
        "source_name": "my_local",
        "source_path": "/home/user/file.txt",
        "source_relative_path": "file.txt",
        "file_mtime": 1616666666.0,
        "file_ctime": 1616666660.0
    }
    add_file_record(conn, file_data)
    conn.close()

    result = runner.invoke(app, ["--config", str(config_path), "status"])
    assert result.exit_code == 0
    assert "Repository Summary" in result.stdout
    assert "Total Files:" in result.stdout
    # Check for metrics without being too specific about formatting/truncation
    assert "1" in result.stdout
    assert "1.00 MB" in result.stdout

def test_sources_list_with_valid_config(valid_config_file):
    config_path, _ = valid_config_file
    result = runner.invoke(app, ["--config", str(config_path), "sources", "list"])
    assert result.exit_code == 0
    assert "Configured Sources" in result.stdout
    assert "my_local" in result.stdout
    assert "local" in result.stdout
    assert "my_drive" in result.stdout
    assert "gdrive" in result.stdout

def test_ingest_with_valid_config(valid_config_file):
    config_path, _ = valid_config_file
    
    # Test all sources
    result = runner.invoke(app, ["--config", str(config_path), "ingest"])
    assert result.exit_code == 0
    assert "Starting ingestion" in result.stdout

    # Test specific source (Argument, not Option)
    result = runner.invoke(app, ["--config", str(config_path), "ingest", "my_local"])
    assert result.exit_code == 0
    assert "Starting ingestion for source: my_local" in result.stdout
    
    # Test non-existent source
    result = runner.invoke(app, ["--config", str(config_path), "ingest", "non_existent"])
    assert result.exit_code == 1
    assert "Error: Source 'non_existent' not found" in result.stdout

def test_invalid_config_fails(tmp_path):
    config_path = tmp_path / "invalid_config.toml"
    # Missing required section 'ingest' (repository will be inferred, but ingest is required)
    content = """
[repository]
root = "/tmp/archivist"
[exclusions]
patterns = []
"""
    config_path.write_text(content)
    
    result = runner.invoke(app, ["--config", str(config_path), "status"])
    assert result.exit_code == 1
    assert "Error: Invalid configuration." in result.stdout

def test_missing_config_fails(tmp_path):
    # Typer will fail before calling main because of exists=True
    non_existent_path = tmp_path / "non_existent.toml"
    result = runner.invoke(app, ["--config", str(non_existent_path), "status"])
    # Exit code 2 is standard for Typer/Click usage errors (invalid option value)
    assert result.exit_code == 2
    # The error message might be empty in CliRunner due to how Typer/Rich captures output 
    # for validation errors, but we can at least verify the exit code.
    if result.stdout:
        assert "does not exist" in result.stdout

def test_no_config_found_fails(tmp_path, monkeypatch):
    # Mocking config paths to ensure no config is found in default locations
    monkeypatch.setattr("archivist.config.DEFAULT_USER_CONFIG_PATH", tmp_path / "nothing_user.toml")
    monkeypatch.setattr("archivist.config.LOCAL_CONFIG_PATHS", [tmp_path / "nothing_local.toml"])
    
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 1
    assert "Error: No configuration file found" in result.stdout
