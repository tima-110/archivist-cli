# Bootstrap Prompt: `archivist` — Personal File Consolidation Tool

## Role & Goal

You are building **`archivist`** — a personal file consolidation and deduplication tool for macOS (with Linux portability as a requirement). The user has 20+ years of files scattered across external drives, local folders, cloud providers (Google Drive, Dropbox, iCloud), FTP servers, and ZIP archives. The goal is a single, clean, deduplicated file repository that can be built up incrementally by running the tool many times against many different sources.

This is a **two-phase system**. Your immediate task is to build Phase 1 (the ingestion engine) completely and robustly. Phase 2 (AI-assisted topic reorganization) should be architecturally stubbed and documented but not implemented yet.

---

## Tech Stack

- **Language**: Python 3.11+
- **CLI framework**: [Typer](https://typer.tiangolo.com/) with [Rich](https://rich.readthedocs.io/) for terminal output and progress
- **Database**: SQLite via the stdlib `sqlite3` module (no ORM needed)
- **Config**: TOML via `tomllib` (stdlib in 3.11+) for config files, `tomli-w` for writing
- **Key third-party libraries**:
  - `google-api-python-client` + `google-auth-oauthlib` — Google Drive
  - `dropbox` — Dropbox SDK
  - `ftplib` — FTP (stdlib)
  - `pathlib` — all local path handling
  - `hashlib` — SHA-256
  - `zipfile`, `tarfile` — archive extraction (stdlib)
  - `pillow` — EXIF date extraction from images
  - `python-magic` — file type detection (cross-platform)

---

## Project Layout

```
archivist/
├── archivist/
│   ├── __init__.py
│   ├── main.py              # Typer CLI entry point
│   ├── config.py            # Config loading and validation
│   ├── db.py                # SQLite schema, queries, session management
│   ├── hasher.py            # SHA-256 streaming file hasher
│   ├── classifier.py        # Determines destination path from file metadata
│   ├── ingestor.py          # Core copy-and-register logic
│   ├── sources/
│   │   ├── __init__.py
│   │   ├── base.py          # Abstract Source class
│   │   ├── local.py         # Local filesystem + external drives
│   │   ├── gdrive.py        # Google Drive source
│   │   ├── dropbox.py       # Dropbox source
│   │   ├── icloud.py        # iCloud (local sync folder)
│   │   ├── ftp.py           # FTP/FTPS source
│   │   └── archive.py       # ZIP/tar extraction wrapper source
│   └── phases/
│       ├── __init__.py
│       ├── ingest.py        # Phase 1: ingest a source
│       ├── cleanup.py       # Phase 1b: source cleanup pass
│       └── reorganize.py    # Phase 2 STUB: AI-assisted reorganization (not implemented)
├── tests/
├── config.example.toml
├── pyproject.toml
└── README.md
```

---

## Configuration System

### Config File Location (in priority order)
1. Path passed via `--config` flag
2. `./archivist.toml` in current directory
3. `~/.config/archivist/config.toml`

### Secrets File
Credentials are stored separately in `~/.config/archivist/secrets.toml` (mode `0600`). The config file references the secrets file path. This keeps credentials out of any project-level config that might be committed to version control. The tool should warn loudly if secrets.toml has world-readable permissions.

### `config.example.toml`

```toml
[repository]
root = "~/Archive"          # All ingested files land here
db_path = "~/Archive/.archivist/archivist.db"
log_path = "~/Archive/.archivist/archivist.log"

[ingest]
# Landing zone folder structure inside repository root.
# Options: "type_year" (default) | "year_type" | "year_month" | "flat"
# type_year produces: Images/2008/, Documents/2015/, Video/2003/, etc.
layout = "type_year"

# Auto-extract ZIP, tar.gz, tar.bz2, .rar archives and ingest contents
extract_archives = true

# After extracting an archive, also keep the original archive file in repo
keep_archive_after_extract = false

# Preserve source file timestamps (mtime/atime) on copied files
preserve_timestamps = true

[exclusions]
# Glob patterns to exclude from ingestion (applied to filename)
patterns = [
  ".DS_Store",
  "Thumbs.db",
  "desktop.ini",
  ".Spotlight-V100",
  ".fseventsd",
  "*.tmp",
  "*.temp",
  "~$*",
  "*.part",
  "*.crdownload",
  ".Trash*",
  "*.app",
  "*.dmg",
  "*.exe",
  "*.pkg",
  "*.msi",
]

[sources]
# Each source is a [[sources.source]] entry.
# type options: "local" | "gdrive" | "dropbox" | "icloud" | "ftp"

[[sources.source]]
name = "External Drive - LaCie"
type = "local"
path = "/Volumes/LaCie"
enabled = true

[[sources.source]]
name = "iCloud Drive"
type = "icloud"
path = "~/Library/Mobile Documents/com~apple~CloudDocs"
enabled = true

[[sources.source]]
name = "Google Drive"
type = "gdrive"
credentials_file = "~/.config/archivist/gdrive_oauth.json"
token_file = "~/.config/archivist/gdrive_token.json"
enabled = true

[[sources.source]]
name = "Dropbox"
type = "dropbox"
# Token read from secrets.toml
secrets_key = "dropbox_access_token"
enabled = true

[[sources.source]]
name = "Old Work FTP"
type = "ftp"
host = "ftp.example.com"
port = 21
remote_path = "/"
use_tls = true
secrets_key = "ftp_example_com"   # looks up [ftp_example_com] in secrets.toml
enabled = false

[secrets_file]
path = "~/.config/archivist/secrets.toml"
```

### `secrets.toml` (user creates this, never committed)
```toml
dropbox_access_token = "sl.xxxxxxxx"

[ftp_example_com]
username = "tim"
password = "hunter2"
```

---

## Database Schema

```sql
CREATE TABLE IF NOT EXISTS files (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    sha256          TEXT NOT NULL UNIQUE,
    repo_path       TEXT NOT NULL,           -- path relative to repository root
    original_name   TEXT NOT NULL,
    size_bytes      INTEGER NOT NULL,
    mime_type       TEXT,
    source_name     TEXT NOT NULL,           -- name field from config source
    source_path     TEXT NOT NULL,           -- original path/url on source
    file_mtime      REAL,                    -- original file mtime (Unix timestamp)
    file_ctime      REAL,                    -- original file ctime
    ingested_at     TEXT NOT NULL,           -- ISO8601 UTC
    is_duplicate    INTEGER NOT NULL DEFAULT 0,   -- 1 if this was a duplicate at ingest time
    duplicate_of    TEXT,                    -- sha256 of the canonical copy if duplicate
    cleanup_flagged INTEGER NOT NULL DEFAULT 0,   -- 1 if flagged for source cleanup
    cleanup_done    INTEGER NOT NULL DEFAULT 0    -- 1 if source file has been deleted
);

CREATE INDEX IF NOT EXISTS idx_sha256 ON files(sha256);
CREATE INDEX IF NOT EXISTS idx_source ON files(source_name, source_path);
CREATE INDEX IF NOT EXISTS idx_ingested ON files(ingested_at);

CREATE TABLE IF NOT EXISTS ingest_runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    source_name     TEXT NOT NULL,
    started_at      TEXT NOT NULL,
    finished_at     TEXT,
    files_scanned   INTEGER DEFAULT 0,
    files_ingested  INTEGER DEFAULT 0,
    files_skipped   INTEGER DEFAULT 0,
    files_duplicate INTEGER DEFAULT 0,
    bytes_ingested  INTEGER DEFAULT 0,
    errors          INTEGER DEFAULT 0,
    status          TEXT DEFAULT 'running'   -- 'running' | 'complete' | 'failed' | 'interrupted'
);
```

---

## File Classification (`classifier.py`)

The classifier determines the destination subfolder for a file. It uses this priority order to determine the file's date:

1. **EXIF DateTimeOriginal** (for JPEG/TIFF/HEIC images)
2. **File mtime** from source
3. **File ctime** from source
4. **Current date** (last resort, logged as a warning)

For `layout = "type_year"` the structure is:

| File category | Folder |
|---|---|
| Images (jpg, jpeg, png, gif, heic, raw, tiff, bmp, webp, svg) | `Images/{YYYY}/` |
| Video (mp4, mov, avi, mkv, m4v, wmv, flv, webm) | `Video/{YYYY}/` |
| Audio (mp3, flac, aac, wav, ogg, m4a, wma, aiff) | `Audio/{YYYY}/` |
| Documents (pdf, doc, docx, xls, xlsx, ppt, pptx, odt, pages, numbers, key) | `Documents/{YYYY}/` |
| Code (py, js, ts, html, css, sh, rb, java, c, cpp, h, go, rs, sql, yaml, toml, json, xml) | `Code/{YYYY}/` |
| Archives (zip, tar, gz, bz2, 7z, rar) — only if keep_archive_after_extract = true | `Archives/{YYYY}/` |
| Everything else | `Other/{YYYY}/` |

**Filename collision handling**: If a file with the same name (but different SHA-256) already exists at the destination, append `_{n}` before the extension, incrementing `n` until unique. This should be rare since dedup catches true duplicates before this point.

---

## Core Ingestion Logic (`ingestor.py`)

The `ingest_file(source_file_handle)` function is the heart of the tool. It must be **atomic and idempotent**:

1. **Stream SHA-256** of the file content (do not load entirely into memory — use 64KB chunks)
2. **Check database** for existing record with this SHA-256
   - If found: log as duplicate, record the duplicate entry (with `is_duplicate=1`, `duplicate_of=<sha256>`), skip copy. Done.
3. **Classify** the file → determine `repo_path`
4. **Copy** the file to `repo_path` (do not move — source is never touched during ingest)
5. **Verify** the copy by hashing the destination file and comparing to source hash
6. **Preserve timestamps**: use `os.utime()` to set mtime/atime on the copied file to match the source
7. **Record** the file in the database
8. If any step from 4 onward fails: **delete the partial destination file** and log the error. Never leave partial files in the repo.

---

## CLI Commands

```
archivist ingest [SOURCE_NAME]
```
Run ingestion against one named source (matches `name` in config) or all enabled sources if omitted. Shows a Rich progress bar per source. Prints a summary table at the end.

```
archivist ingest --dry-run [SOURCE_NAME]
```
Scan and hash everything, report what would be copied/skipped, but make zero changes to the repository or database.

```
archivist status
```
Print a summary of the repository: total files, total size, breakdown by type and year, number of duplicates on record, number of flagged-for-cleanup source files.

```
archivist duplicates [--export duplicates.csv]
```
List all recorded duplicates. Optionally export to CSV. Shows original canonical path and all duplicate source paths.

```
archivist flag-cleanup SOURCE_NAME
```
For a named source, flag all its successfully-ingested files (confirmed in repo by hash) as `cleanup_flagged=1`. Prints a list of what will be flagged. Requires `--confirm` flag to actually write flags.

```
archivist cleanup SOURCE_NAME --confirm
```
For a named source, delete all `cleanup_flagged=1` + `cleanup_done=0` files from the source. Re-verifies the hash in the repo is still valid before each deletion. Sets `cleanup_done=1` on success. This command should be implemented for local sources first; cloud and FTP cleanup can be stubbed with a clear TODO.

```
archivist sources list
```
List all configured sources with their enabled status, type, and last ingest run date/stats.

```
archivist auth gdrive
archivist auth dropbox
```
Walk through OAuth flows for cloud providers and save tokens to the configured paths.

```
archivist db export --output archive_manifest.json
```
Export the full file database to JSON (one record per line, newline-delimited JSON) for use with external tools or backup verification.

---

## Source Implementations

### `sources/base.py`
Define an abstract `Source` class with:
- `scan() -> Iterator[FileHandle]` — yields `FileHandle` objects (name, size, mtime, a `read()` method, `source_path` string)
- `delete(file_handle)` — used by cleanup pass; raise `NotImplementedError` by default
- `test_connection() -> bool` — used by `sources list` command

### `sources/local.py`
- Recursively walks the path using `pathlib.Path.rglob('*')`
- Skips exclusion patterns (check filename against config exclusion globs)
- Handles symlinks: follow them but detect cycles
- Handles permission errors gracefully: log and continue

### `sources/gdrive.py`
- Uses Google Drive API v3
- Recursively lists all files using `files.list` with pagination
- Downloads file content via `files.get(fileId, alt='media')`
- Preserves `modifiedTime` from Drive metadata as mtime
- Handles Google Workspace files (Docs, Sheets, Slides): export as PDF and ingest the PDF. Log that this was done.
- OAuth2 flow stores token to the configured `token_file`. Implement token refresh.

### `sources/dropbox.py`
- Uses Dropbox Python SDK v11+
- Recursively lists using `files_list_folder` with pagination (`files_list_folder_continue`)
- Downloads via `files_download`
- Preserves `client_modified` as mtime

### `sources/icloud.py`
- iCloud on macOS syncs to a local directory — treat this as a `local` source
- Special handling: files may be "evicted" (stub files). Detect stubs by checking for `com.apple.icloud` extended attributes or zero-byte files with `.icloud` prefixes. Log these and skip rather than ingesting zero-byte stubs. Print a warning suggesting the user download the files first via Finder or `brctl download`.

### `sources/ftp.py`
- Uses `ftplib.FTP` (plain) or `ftplib.FTP_TLS` (when `use_tls = true`)
- Recursively lists directories using `MLSD` command; fall back to `LIST` parsing if MLSD not supported
- Streams file download directly to the hasher/ingestor without writing a temp file to disk where possible
- Preserves mtime from MLSD facts (`modify` field) if available

### `sources/archive.py`
- Wraps `zipfile.ZipFile` and `tarfile.open`
- On first encounter of an archive file (from any source), extract to a temp directory, then present contents as a virtual source to the ingestor
- Each extracted file's `source_path` is recorded as `archive:///path/to/archive.zip::internal/path/file.txt`
- Clean up temp directory after ingestion of all contents

---

## Error Handling & Resilience

- **Every source scan is wrapped in a try/except**. Errors on individual files are logged to the log file and to the DB run record (`errors` counter incremented), but ingestion continues.
- **Interrupted runs** are recoverable: on next run, files already in the DB are skipped by SHA-256. The `ingest_runs` record is updated to `status = 'interrupted'` via an `atexit` handler.
- **Network errors** on cloud/FTP sources: implement retry with exponential backoff (3 attempts, 2s/4s/8s). After 3 failures, log and skip the file.
- **Disk full**: check available disk space before each copy. If less than 500MB remains, abort with a clear error message.
- **Log file**: use Python `logging` module. Log to both stderr (INFO level) and the configured log file (DEBUG level). Log file is appended, not overwritten.

---

## Phase 2 Stub (`phases/reorganize.py`)

Do not implement Phase 2 yet. Create the file with a clear docstring explaining the planned design:

> **Phase 2 — AI-Assisted Reorganization (NOT YET IMPLEMENTED)**
>
> After Phase 1 ingestion, the repository will be organized by type/year in a "landing zone." Phase 2 will allow the user to define named topics (e.g., "Emerson Job 2005-2011", "iOS Development", "Family Photos") and use a Claude Code agent session to:
> 1. Sample file names, paths, and metadata from the DB
> 2. Propose topic assignments for files or folders
> 3. Move files within the repository (updating DB `repo_path` records accordingly)
> 4. Support iterative refinement — run many times, building up the topic structure gradually
>
> Key constraint: Phase 2 must never lose files. All moves are within the repository root, SHA-256 is re-verified after each move, and the DB is the source of truth.

---

## Testing Requirements

- Write tests using `pytest`
- Provide fixtures for: a temp repository directory, a populated in-memory SQLite DB, a mock local source with sample files of each type
- Must test:
  - SHA-256 deduplication (same content, different names → second is skipped)
  - Filename collision handling (same name, different content → `_1` suffix)
  - Timestamp preservation
  - Exclusion pattern matching
  - Archive extraction and ingestion of contents
  - Interrupted run recovery (mock a crash mid-run, re-run, verify no double-ingestion)
  - Dry-run produces zero side effects

---

## Implementation Order

Build in this sequence to maintain a working tool at each step:

1. **DB schema + `db.py`** — schema creation, basic CRUD, hash lookup
2. **Config loading + validation** — parse TOML, validate required fields, warn on missing secrets
3. **Hasher + Classifier** — unit-testable, no I/O dependencies
4. **Ingestor core** — the atomic copy-hash-verify-record loop
5. **Local source** — first working end-to-end ingest
6. **CLI scaffold** — `ingest`, `status`, `sources list` commands working
7. **iCloud source** — trivial extension of local
8. **Archive source** — ZIP/tar extraction wrapper
9. **FTP source**
10. **Dropbox source** (requires SDK setup)
11. **Google Drive source** (requires OAuth setup — most complex)
12. **`flag-cleanup` + `cleanup` commands**
13. **`duplicates` + `db export` commands**
14. **Tests**
15. **README** with setup instructions for each source type, including Google OAuth app setup

---

## README Must Cover

- Installation (`pip install -e .` or pipx)
- Creating the config and secrets files (with permissions warning)
- First run walkthrough against a local directory
- How to set up Google Drive OAuth credentials (create a project in Google Cloud Console, enable Drive API, download `credentials.json`)
- How to get a Dropbox access token
- How to configure FTP sources
- How to run a dry-run before committing
- How to do a cleanup pass safely

---

## Non-Negotiable Constraints

1. **Never delete or modify source files** during an ingest run — only during an explicit `cleanup` command with `--confirm`
2. **Never ingest without verifying** the copy hash matches the source hash
3. **Always be resumable** — a killed process must leave the repository and DB in a consistent state
4. **Cross-platform path handling** — use `pathlib.Path` everywhere, never string concatenation for paths
5. **Secrets never in logs** — scrub passwords and tokens from all log output
6. **iCloud stub files must be detected and skipped**, not ingested as zero-byte files
