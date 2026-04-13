import pytest
import tomllib
from typer.testing import CliRunner
from pathlib import Path
from archivist.main import app
import archivist.config as config_lib

runner = CliRunner()

@pytest.fixture
def mock_user_config(tmp_path, monkeypatch):
    user_config_dir = tmp_path / "user_config"
    user_config_dir.mkdir()
    config_path = user_config_dir / "config.toml"
    # Ensure DEFAULT_USER_CONFIG_PATH is redirected to tmp_path
    monkeypatch.setattr(config_lib, "DEFAULT_USER_CONFIG_PATH", config_path)
    monkeypatch.setattr(config_lib, "USER_CONFIG_DIR", user_config_dir)
    return config_path

def test_init_command_interactive(tmp_path, mock_user_config):
    repo_path = tmp_path / "my_repo"
    
    # Inputs:
    # 1. Repository root: {repo_path}
    # 2. Organization layout: [Enter] (default: preserve)
    # 3. Standard exclusions: [Enter] (default: y)
    inputs = f"{repo_path}\n\n\n"
    
    # Run command
    result = runner.invoke(app, ["init"], input=inputs)
    
    if result.exit_code != 0:
        print(result.stdout)
        if result.exception:
            import traceback
            traceback.print_exception(result.exception)
            
    assert result.exit_code == 0
    assert "Success!" in result.stdout
    assert str(repo_path.resolve()) in result.stdout
    
    assert (repo_path / ".archivist" / "config.toml").exists()
    assert (repo_path / ".archivist" / "archivist.db").exists()
    
    # Verify repo config content
    with open(repo_path / ".archivist" / "config.toml", "rb") as f:
        config = tomllib.load(f)
    
    assert config["repository"]["root"] == str(repo_path.resolve())
    assert config["ingest"]["layout"] == "preserve"
    
    # Verify global config updated
    with open(mock_user_config, "rb") as f:
        global_config = tomllib.load(f)
    assert global_config["active_repository"] == str(repo_path.resolve())

def test_init_command_with_path_argument(tmp_path, mock_user_config):
    repo_path = tmp_path / "arg_repo"
    
    # Inputs:
    # 1. Repository root: [Enter] (accept the default which is repo_path)
    # 2. Organization layout: year_type
    # 3. Standard exclusions: n
    inputs = f"\nyear_type\nn\n"
    
    result = runner.invoke(app, ["init", str(repo_path)], input=inputs)
    
    assert result.exit_code == 0
    
    assert (repo_path / ".archivist" / "config.toml").exists()
    
    with open(repo_path / ".archivist" / "config.toml", "rb") as f:
        config = tomllib.load(f)
        
    assert config["ingest"]["layout"] == "year_type"
    assert config["exclusions"]["patterns"] == []

def test_init_help():
    result = runner.invoke(app, ["init", "--help"])
    assert result.exit_code == 0
    assert "Initialize a new archivist repository" in result.stdout
