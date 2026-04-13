import typer
import click
import logging
import json
import tempfile
import shutil
import datetime
from rich.console import Console
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, DownloadColumn, TransferSpeedColumn
from typing import Optional, List, Dict, Any
from pathlib import Path
import archivist.config as config_lib
import archivist.db as db_lib
import archivist.ingestor as ingestor_lib
import archivist.init as init_lib
from archivist.sources.base import Source, FileHandle

app = typer.Typer(help="Archivist CLI - Personal Media Archiving Tool.")
sources_app = typer.Typer(help="Manage ingestion sources.")
db_app = typer.Typer(help="Database management and maintenance.")
auth_app = typer.Typer(help="Authentication for cloud sources.")

app.add_typer(sources_app, name="sources")
app.add_typer(db_app, name="db")
app.add_typer(auth_app, name="auth")

console = Console()

# Setup logging
logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("archivist")

def get_source_instance(source_config: Dict[str, Any], global_config: Dict[str, Any]) -> Optional[Source]:
    source_type = source_config.get("type")
    name = source_config.get("name")
    
    # Inject secrets into source config
    source_config["secrets"] = global_config.get("secrets", {})
    
    try:
        if source_type == "local":
            from archivist.sources.local import LocalSource
            return LocalSource(name, source_config)
        elif source_type == "gdrive":
            from archivist.sources.gdrive import GDriveSource
            return GDriveSource(name, source_config)
        elif source_type == "dropbox":
            from archivist.sources.dropbox import DropboxSource
            return DropboxSource(name, source_config)
        elif source_type == "icloud":
            from archivist.sources.icloud import ICloudSource
            return ICloudSource(name, source_config)
        elif source_type == "ftp":
            from archivist.sources.ftp import FTPSource
            return FTPSource(name, source_config)
        elif source_type == "archive":
            from archivist.sources.archive import ArchiveSource
            return ArchiveSource(name, source_config)
    except Exception as e:
        console.print(f"[red]Error initializing source '{name}' ({source_type}): {e}[/red]")
    return None

def check_disk_space(repo_root: Path, min_mb: int = 500) -> bool:
    try:
        check_path = repo_root
        while not check_path.exists() and check_path.parent != check_path:
            check_path = check_path.parent
        
        _, _, free = shutil.disk_usage(check_path)
        return (free // (1024 * 1024)) >= min_mb
    except Exception:
        return True

@app.callback()
def main(
    ctx: typer.Context,
    config: Optional[Path] = typer.Option(
        None, "--config", "-c", help="Path to the configuration file.", exists=True, file_okay=True, dir_okay=False, readable=True
    ),
):
    """
    Archivist CLI - Personal Media Archiving Tool.
    """
    if ctx.invoked_subcommand == "init":
        return

    try:
        cfg = config_lib.load_config(config)
        if not config_lib.validate_config(cfg):
            console.print("[red]Error: Invalid configuration.[/red]")
            raise typer.Exit(code=1)
        ctx.obj = cfg
        
        log_path = cfg.get("repository", {}).get("log_path")
        if log_path:
            init_lib.setup_repo_logging(Path(log_path).expanduser())
            
    except FileNotFoundError as e:
        console.print(f"[red]Error: {e}[/red]")
        raise typer.Exit(code=1)
    except Exception as e:
        console.print(f"[red]Error loading config: {e}[/red]")
        raise typer.Exit(code=1)

@app.command()
def init(
    path: Optional[Path] = typer.Argument(
        None, 
        help="Path where the repository should be initialized.",
        file_okay=False,
        dir_okay=True,
        writable=True,
        resolve_path=True,
    ),
):
    """
    Initialize a new archivist repository with interactive setup.
    """
    console.print("[bold cyan]Archivist Repository Initialization[/bold cyan]")
    
    if path is None:
        path = Path.cwd()
    
    # Interactive prompts
    repo_path_str = typer.prompt("Repository root", default=str(path))
    repo_path = Path(repo_path_str).resolve()
    
    # Check for existing repository
    dot_archivist = repo_path / ".archivist"
    if dot_archivist.exists():
        expected_files = ["archivist.db", "config.toml", "archivist.log"]
        missing_files = [f for f in expected_files if not (dot_archivist / f).exists()]
        
        if not missing_files:
            console.print(f"\n[yellow]Repository already exists at {repo_path}.[/yellow]")
            if not typer.confirm("Re-verify/initialize anyway?", default=False):
                raise typer.Exit()
        else:
            console.print(f"\n[yellow]Partial repository found at {repo_path}.[/yellow]")
            console.print(f"Missing files: {', '.join(missing_files)}")
            if not typer.confirm("Repair/complete initialization?", default=True):
                raise typer.Exit()

    layout = typer.prompt(
        "Organization layout",
        default="preserve",
        type=click.Choice(["preserve", "type_year", "year_type", "year_month", "flat"])
    )
    
    add_std_exclusions = typer.confirm("Add standard exclusions (.DS_Store, *.tmp, etc.)?", default=True)
    
    exclusions = None
    if add_std_exclusions:
        exclusions = [
            "**/.*",
            "**/node_modules/**",
            "**/__pycache__/**",
            "**/.git/**",
            "**/.DS_Store",
            "**/*.tmp",
            "**/thumbs.db",
            "**/desktop.ini"
        ]
    else:
        exclusions = []

    console.print(f"\nInitializing repository at: [green]{repo_path}[/green]")
    
    try:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console
        ) as progress:
            progress.add_task(description="Creating repository structure...", total=None)
            init_lib.initialize_repository(
                target_path=repo_path,
                organization_layout=layout,
                exclusion_patterns=exclusions
            )
            
        console.print(f"\n[bold green]Success![/bold green] Repository initialized.")
        console.print(f"Database and config created in [cyan]{repo_path}/.archivist/[/cyan]")
        console.print(f"Global active repository set to [cyan]{repo_path}[/cyan]")
        
    except Exception as e:
        console.print(f"\n[bold red]Error:[/bold red] Failed to initialize repository: {e}")
        raise typer.Exit(code=1)

@app.command()
def status(ctx: typer.Context):
    """
    Show repository status and summary.
    """
    cfg = ctx.obj
    db_path = cfg["repository"]["db_path"]
    
    try:
        conn = db_lib.initialize_db(db_path)
        
        cursor = conn.execute("SELECT COUNT(*) as count, SUM(size_bytes) as total_size FROM files")
        row = cursor.fetchone()
        file_count = row["count"] if row else 0
        total_size = (row["total_size"] if row and row["total_size"] else 0)
        
        cursor = conn.execute("SELECT COUNT(DISTINCT source_name) as source_count FROM files")
        row = cursor.fetchone()
        ingested_source_count = row["source_count"] if row else 0

        cursor = conn.execute("SELECT started_at, status FROM ingest_runs ORDER BY id DESC LIMIT 1")
        last_run = cursor.fetchone()

        cursor = conn.execute("SELECT COUNT(*) as count FROM files WHERE is_duplicate = 1")
        row = cursor.fetchone()
        duplicate_count = row["count"] if row else 0

        cursor = conn.execute("SELECT COUNT(*) as count FROM files WHERE cleanup_flagged = 1 AND cleanup_done = 0")
        row = cursor.fetchone()
        flagged_count = row["count"] if row else 0

        table = Table(title="Repository Summary", show_header=False, box=None)
        table.add_column("Metric", style="cyan", justify="right")
        table.add_column("Value", style="white")
        
        table.add_row("Total Files:", f"{file_count:,}")
        table.add_row("Total Size:", f"{total_size / (1024*1024):.2f} MB")
        table.add_row("Unique Content:", f"{file_count - duplicate_count:,}")
        table.add_row("Duplicates:", f"{duplicate_count:,}")
        table.add_row("Flagged for Cleanup:", f"{flagged_count:,}")
        table.add_row("Sources with Data:", str(ingested_source_count))
        table.add_row("Last Ingest:", f"{last_run['started_at']} ({last_run['status']})" if last_run else "Never")
        table.add_row("Repository Root:", str(cfg["repository"]["root"]))
        table.add_row("Database Path:", str(db_path))
        
        console.print(table)
    except Exception as e:
        console.print(f"[red]Error accessing database: {e}[/red]")
        raise typer.Exit(code=1)

@sources_app.command("list")
def sources_list(ctx: typer.Context):
    """
    List all configured ingestion sources.
    """
    cfg = ctx.obj
    sources = cfg.get("sources", {}).get("source", [])
    
    if not sources:
        console.print("No sources configured.")
        return

    table = Table(title="Configured Sources")
    table.add_column("Name", style="cyan")
    table.add_column("Type", style="magenta")
    table.add_column("Enabled", style="yellow")
    table.add_column("Details", style="green")
    
    for source in sources:
        enabled = source.get("enabled", True)
        details_list = []
        for k, v in source.items():
            if k not in ["name", "type", "enabled", "secrets", "secrets_key"]:
                details_list.append(f"{k}={v}")
        table.add_row(
            source["name"], 
            source["type"], 
            "[green]Yes[/green]" if enabled else "[red]No[/red]", 
            ", ".join(details_list)
        )
    
    console.print(table)

@app.command()
def ingest(
    ctx: typer.Context,
    source_name: Optional[str] = typer.Argument(None, help="Name of the specific source to ingest from."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Simulate ingestion without making changes.")
):
    """
    Ingest files from configured sources.
    """
    cfg = ctx.obj
    all_sources = cfg.get("sources", {}).get("source", [])
    
    sources_to_process = []
    if source_name:
        target = next((s for s in all_sources if s["name"] == source_name), None)
        if not target:
            console.print(f"[red]Error: Source '{source_name}' not found.[/red]")
            raise typer.Exit(code=1)
        sources_to_process = [target]
    else:
        sources_to_process = [s for s in all_sources if s.get("enabled", True)]
    
    if not sources_to_process:
        console.print("[yellow]No enabled sources to ingest.[/yellow]")
        return

    db_path = cfg["repository"]["db_path"]
    repo_root = Path(cfg["repository"]["root"]).expanduser()
    conn = db_lib.initialize_db(db_path)
    
    if dry_run:
        console.print("[bold yellow]DRY RUN: No changes will be made to the repository or database.[/bold yellow]\n")

    summary_stats = []

    for source_cfg in sources_to_process:
        name = source_cfg["name"]
        console.print(f"Starting ingestion for source: [cyan]{name}[/cyan]")
        
        source_inst = get_source_instance(source_cfg, cfg)
        if not source_inst:
            continue
            
        run_id = db_lib.start_ingest_run(conn, name)
        stats = {
            "files_scanned": 0,
            "files_ingested": 0,
            "files_skipped": 0,
            "files_duplicate": 0,
            "bytes_ingested": 0,
            "errors": 0
        }
        
        try:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
                "•",
                DownloadColumn(),
                "•",
                TransferSpeedColumn(),
                console=console
            ) as progress:
                task = progress.add_task(f"Scanning {name}...", total=None)
                
                for handle in source_inst.scan():
                    stats["files_scanned"] += 1
                    
                    if not check_disk_space(repo_root):
                        console.print("\n[red]Error: Disk space low (less than 500MB). Aborting ingestion.[/red]")
                        db_lib.finish_ingest_run(conn, run_id, "failed")
                        raise typer.Exit(code=1)

                    temp_file_path = None
                    try:
                        source_path_to_use = None
                        
                        if hasattr(handle, 'path'):
                            source_path_to_use = handle.path
                        else:
                            progress.update(task, description=f"Downloading: {handle.name}")
                            with tempfile.NamedTemporaryFile(delete=False, prefix="archivist_") as tmp:
                                with handle.open() as src:
                                    shutil.copyfileobj(src, tmp)
                                temp_file_path = Path(tmp.name)
                                source_path_to_use = temp_file_path
                        
                        progress.update(task, description=f"Ingesting: {handle.name}")
                        success = ingestor_lib.ingest_file(
                            conn=conn,
                            source_file_path=source_path_to_use,
                            config=cfg,
                            source_name=name,
                            run_id=run_id,
                            dry_run=dry_run,
                            relative_path=handle.relative_path
                        )
                        
                        if success:
                            stats["files_ingested"] += 1
                            stats["bytes_ingested"] += handle.size
                        else:
                            stats["errors"] += 1
                            
                    except Exception as e:
                        logger.error(f"Error ingesting '{handle.source_path}': {e}")
                        stats["errors"] += 1
                    finally:
                        if temp_file_path and temp_file_path.exists():
                            temp_file_path.unlink()
                    
                    if stats["files_scanned"] % 10 == 0:
                        db_lib.update_ingest_run(conn, run_id, stats)
                    
                    progress.update(task, description=f"Processed {stats['files_scanned']} files")

            db_lib.update_ingest_run(conn, run_id, stats)
            db_lib.finish_ingest_run(conn, run_id, "complete" if not dry_run else "complete (dry-run)")
            
            console.print(f"[green]Completed source: {name}[/green]")
            summary_stats.append((name, stats))
            
        except KeyboardInterrupt:
            console.print(f"\n[yellow]Ingestion interrupted for source: {name}[/yellow]")
            db_lib.finish_ingest_run(conn, run_id, "interrupted")
            summary_stats.append((name, stats))
            break
        except Exception as e:
            console.print(f"[red]Failed source: {name} - {e}[/red]")
            db_lib.finish_ingest_run(conn, run_id, "failed")
            summary_stats.append((name, stats))

    if summary_stats:
        table = Table(title="Ingest Summary")
        table.add_column("Source", style="cyan")
        table.add_column("Scanned", justify="right")
        table.add_column("Ingested", justify="right", style="green")
        table.add_column("Errors", justify="right", style="red")
        table.add_column("Size", justify="right")
        
        for name, s in summary_stats:
            table.add_row(
                name, 
                str(s["files_scanned"]), 
                str(s["files_ingested"]), 
                str(s["errors"]), 
                f"{s['bytes_ingested'] / (1024*1024):.2f} MB"
            )
        console.print(table)

@app.command("duplicates")
def duplicates_list(
    ctx: typer.Context,
    export: Optional[Path] = typer.Option(None, "--export", help="Export duplicates to a CSV file.")
):
    """
    List or export recorded duplicates.
    """
    cfg = ctx.obj
    db_path = cfg["repository"]["db_path"]
    conn = db_lib.initialize_db(db_path)
    
    query = """
    SELECT f1.original_name, f1.source_name, f1.source_path, f1.size_bytes, f2.repo_path as canonical_repo_path
    FROM files f1
    JOIN files f2 ON f1.duplicate_of = f2.sha256
    WHERE f1.is_duplicate = 1
    """
    
    try:
        cursor = conn.execute(query)
        rows = cursor.fetchall()
        
        if not rows:
            console.print("No duplicates recorded.")
            return
            
        if export:
            import csv
            with open(export, 'w', newline='') as csvfile:
                if rows:
                    writer = csv.DictWriter(csvfile, fieldnames=rows[0].keys())
                    writer.writeheader()
                    for row in rows:
                        writer.writerow(dict(row))
            console.print(f"[green]Exported {len(rows)} duplicates to {export}[/green]")
        else:
            table = Table(title="Recorded Duplicates")
            table.add_column("Name", style="cyan")
            table.add_column("Source", style="magenta")
            table.add_column("Canonical Repo Path", style="green")
            
            for row in rows:
                table.add_row(row["original_name"], row["source_name"], row["canonical_repo_path"])
            
            console.print(table)
            console.print(f"\nTotal duplicates: {len(rows)}")
            
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
        raise typer.Exit(code=1)

@app.command("flag-cleanup")
def flag_cleanup(
    ctx: typer.Context,
    source_name: str = typer.Argument(..., help="Name of the source to flag."),
    confirm: bool = typer.Option(False, "--confirm", help="Actually write the flags to the database.")
):
    """
    Flag successfully ingested files from a source for deletion.
    """
    cfg = ctx.obj
    db_path = cfg["repository"]["db_path"]
    conn = db_lib.initialize_db(db_path)
    
    all_sources = cfg.get("sources", {}).get("source", [])
    if not any(s["name"] == source_name for s in all_sources):
        console.print(f"[red]Error: Source '{source_name}' not found in configuration.[/red]")
        raise typer.Exit(code=1)

    query_select = "SELECT source_path FROM files WHERE source_name = ? AND cleanup_done = 0 AND cleanup_flagged = 0"
    
    try:
        cursor = conn.execute(query_select, (source_name,))
        files = cursor.fetchall()
        
        if not files:
            console.print(f"No new files to flag for source '{source_name}'.")
            return
            
        console.print(f"Found [bold]{len(files)}[/bold] files to flag in source '{source_name}':")
        for f in files[:10]:
            console.print(f"  - {f['source_path']}")
        if len(files) > 10:
            console.print(f"  ... and {len(files) - 10} more.")
            
        if not confirm:
            console.print("\n[yellow]Dry run. Use --confirm to actually flag these files.[/yellow]")
            return
            
        query_update = "UPDATE files SET cleanup_flagged = 1 WHERE source_name = ? AND cleanup_done = 0"
        with conn:
            conn.execute(query_update, (source_name,))
        
        console.print(f"\n[green]Successfully flagged {len(files)} files for cleanup.[/green]")
        
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")
        raise typer.Exit(code=1)

@app.command("cleanup")
def cleanup(
    ctx: typer.Context,
    source_name: str = typer.Argument(..., help="Name of the source to clean up."),
    confirm: bool = typer.Option(False, "--confirm", help="Actually delete the files.")
):
    """
    Delete flagged files from a source. (Currently implemented for local sources).
    """
    cfg = ctx.obj
    db_path = cfg["repository"]["db_path"]
    repo_root = Path(cfg["repository"]["root"]).expanduser()
    conn = db_lib.initialize_db(db_path)
    
    source_cfg = next((s for s in cfg.get("sources", {}).get("source", []) if s["name"] == source_name), None)
    if not source_cfg:
        console.print(f"[red]Error: Source '{source_name}' not found.[/red]")
        raise typer.Exit(code=1)
        
    if source_cfg["type"] not in ["local", "icloud"]:
        console.print(f"[yellow]Cleanup not yet implemented for source type '{source_cfg['type']}'.[/yellow]")
        console.print("Only local and icloud sources are currently supported for cleanup.")
        return

    if not confirm:
        console.print("[yellow]Cleanup requires --confirm flag to proceed.[/yellow]")
        return

    query = "SELECT id, sha256, repo_path, source_path, is_duplicate, duplicate_of FROM files WHERE source_name = ? AND cleanup_flagged = 1 AND cleanup_done = 0"
    
    try:
        cursor = conn.execute(query, (source_name,))
        files = cursor.fetchall()
        
        if not files:
            console.print(f"No flagged files found for source '{source_name}'.")
            return
            
        console.print(f"Cleaning up [bold]{len(files)}[/bold] files from source '{source_name}'...")
        
        import archivist.hasher as hasher
        
        success_count = 0
        error_count = 0
        
        with Progress(console=console) as progress:
            task = progress.add_task("Deleting files...", total=len(files))
            
            for file_rec in files:
                file_id = file_rec["id"]
                expected_sha256 = file_rec["sha256"]
                if file_rec["is_duplicate"]:
                    expected_sha256 = file_rec["duplicate_of"]

                repo_file_path = repo_root / file_rec["repo_path"]
                source_path = Path(file_rec["source_path"])
                
                if not repo_file_path.exists():
                    logger.error(f"Repository file missing: {repo_file_path}. Aborting deletion of {source_path}")
                    error_count += 1
                    progress.advance(task)
                    continue
                    
                actual_sha256 = hasher.compute_sha256(repo_file_path)
                if actual_sha256 != expected_sha256:
                    logger.error(f"Repository file hash mismatch: {repo_file_path}. Aborting deletion of {source_path}")
                    error_count += 1
                    progress.advance(task)
                    continue
                
                try:
                    if source_path.exists():
                        source_path.unlink()
                        with conn:
                            conn.execute("UPDATE files SET cleanup_done = 1 WHERE id = ?", (file_id,))
                        success_count += 1
                    else:
                        logger.warning(f"Source file already gone: {source_path}")
                        with conn:
                            conn.execute("UPDATE files SET cleanup_done = 1 WHERE id = ?", (file_id,))
                        success_count += 1
                except Exception as e:
                    logger.error(f"Failed to delete {source_path}: {e}")
                    error_count += 1
                
                progress.advance(task)

        console.print(f"\n[green]Cleanup complete.[/green]")
        console.print(f"  - Successfully deleted: {success_count}")
        console.print(f"  - Errors: {error_count}")
        
    except Exception as e:
        console.print(f"[red]Error during cleanup: {e}[/red]")
        raise typer.Exit(code=1)

@db_app.command("export")
def db_export(
    ctx: typer.Context,
    output: Path = typer.Option(..., "--output", "-o", help="Path to the output JSON file.")
):
    """
    Export the full file database to newline-delimited JSON.
    """
    cfg = ctx.obj
    db_path = cfg["repository"]["db_path"]
    conn = db_lib.initialize_db(db_path)
    
    try:
        cursor = conn.execute("SELECT * FROM files")
        count = 0
        with open(output, 'w') as f:
            for row in cursor:
                d = dict(row)
                f.write(json.dumps(d) + "\n")
                count += 1
        console.print(f"[green]Exported {count} records to {output}[/green]")
    except Exception as e:
        console.print(f"[red]Error exporting database: {e}[/red]")
        raise typer.Exit(code=1)

@auth_app.command("gdrive")
def auth_gdrive(ctx: typer.Context):
    """
    Authenticate with Google Drive.
    """
    cfg = ctx.obj
    sources = cfg.get("sources", {}).get("source", [])
    gdrive_cfg = next((s for s in sources if s["type"] == "gdrive"), None)
    
    if not gdrive_cfg:
        console.print("[red]No Google Drive source found in configuration.[/red]")
        return
        
    from archivist.sources.gdrive import GDriveSource
    source = GDriveSource(gdrive_cfg["name"], gdrive_cfg)
    try:
        console.print("Starting Google Drive authentication...")
        source._get_credentials()
        console.print("[green]Successfully authenticated with Google Drive.[/green]")
    except Exception as e:
        console.print(f"[red]Authentication failed: {e}[/red]")

@auth_app.command("dropbox")
def auth_dropbox(ctx: typer.Context):
    """
    Instructions for Dropbox authentication.
    """
    console.print("Dropbox authentication currently requires a manually generated access token.")
    console.print("1. Go to https://www.dropbox.com/developers/apps")
    console.print("2. Create a new app with 'Full Dropbox' or 'App folder' access.")
    console.print("3. Generate a 'Generated access token'.")
    console.print("4. Add this token to your secrets.toml file.")

if __name__ == "__main__":
    app()
