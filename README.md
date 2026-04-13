# archivist

A personal file consolidation and deduplication tool for macOS and Linux.

`archivist` helps you gather files scattered across external drives, local folders, cloud providers (Google Drive, Dropbox, iCloud), FTP servers, and ZIP archives into a single, clean, deduplicated repository.

## Features

- **Content-Based Deduplication**: Uses SHA-256 hashing to ensure only unique files are stored.
- **Multi-Source Support**: Ingest from Local, Google Drive, Dropbox, iCloud, and FTP/FTPS.
- **Flexible Organization**: Choose a layout that suits your archive — `preserve` (original structure), `type_year` (Photos/Videos by year), `year_type`, `year_month`, or `flat`.
- **Archive Extraction**: Automatically extracts ZIP/Tar archives and ingests their contents.
- **Safe Ingestion**: Atomic copy-verify-record loop ensures data integrity.
- **Maintenance Tools**: Track duplicates, flag files for cleanup, and export database records.

## Installation

```bash
pip install -e .
```

## Quick Start

### 1. Initialize a repository

```bash
archivist init
```

This interactive command creates the repository structure, database, and config at the target path. Defaults to `preserve` layout (keeps original file paths) — select `type_year` if you prefer organizing by category then year.

### 2. Configure sources

Edit `archivist.toml` in the current directory or `~/.config/archivist/config.toml`.

Example `archivist.toml`:
```toml
[repository]
root = "~/Archive"
db_path = "~/Archive/.archivist/archivist.db"
log_path = "~/Archive/.archivist/archivist.log"

[ingest]
layout = "preserve"
year_file_types = ["jpg", "jpeg"]

[exclusions]
patterns = ["**/.*", "**/node_modules/**", "**/__pycache__/**"]

[[sources.source]]
name = "My Photos"
type = "local"
path = "~/Pictures"
enabled = true
```

**Layout options:**
- `preserve` — keep original directory structure (default)
- `type_year` — organize as `Images/2024/`, `Video/2024/`, etc.
- `year_type` — organize as `2024/Images/`, `2024/Video/`, etc.
- `year_month` — organize as `2024/01/Images/`, `2024/02/Images/`, etc.
- `flat` — all files in a single directory (deduplication still applies)

**Source types:** `local`, `gdrive`, `dropbox`, `icloud`, `ftp`, `archive`

### 3. Ingest

```bash
archivist ingest
```

Preview without making changes:
```bash
archivist ingest --dry-run
```

Ingest from a specific source:
```bash
archivist ingest <source-name>
```

### 4. Status

```bash
archivist status
```

## Commands

| Command | Description |
|---------|-------------|
| `archivist init [path]` | Initialize a repository (interactive) |
| `archivist ingest [source]` | Ingest from all enabled sources or a named source |
| `archivist status` | Show repository summary |
| `archivist sources list` | List configured sources |
| `archivist duplicates [--export path]` | List or export duplicates |
| `archivist flag-cleanup <source> [--confirm]` | Mark ingested files for deletion |
| `archivist cleanup <source> --confirm` | Delete flagged files |
| `archivist db export -o <path>` | Export database to newline-delimited JSON |
| `archivist auth gdrive` | Authenticate with Google Drive |
| `archivist auth dropbox` | Dropbox authentication instructions |

## Development

```bash
python3 -m pytest tests/
```

## License

MIT
