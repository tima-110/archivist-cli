# archivist

A personal file consolidation and deduplication tool for macOS and Linux.

`archivist` helps you gather files scattered across external drives, local folders, cloud providers (Google Drive, Dropbox, iCloud), FTP servers, and ZIP archives into a single, clean, deduplicated repository.

## Features

- **Content-Based Deduplication**: Uses SHA-256 hashing to ensure only unique files are stored.
- **Multi-Source Support**: Ingest from Local, Google Drive, Dropbox, iCloud, and FTP/FTPS.
- **Automated Organization**: Sorts files by type and year into a standardized directory structure.
- **Archive Extraction**: Automatically extracts ZIP/Tar archives and ingests their contents.
- **Safe Ingestion**: Atomic copy-verify-record loop ensures data integrity.
- **Maintenance Tools**: Track duplicates, flag files for cleanup, and export database records.

## Installation

```bash
pip install -e .
```

## Usage

### 1. Configure

Create an `archivist.toml` file in the current directory or `~/.config/archivist/config.toml`.

Example `archivist.toml`:
```toml
[repository]
root = "~/Archive"
db_path = "~/Archive/.archivist/archivist.db"
log_path = "~/Archive/.archivist/archivist.log"

[ingest]
layout = "type_year"

[exclusions]
patterns = ["*.tmp", ".DS_Store"]

[[sources.source]]
name = "My Photos"
type = "local"
path = "~/Pictures"
enabled = true
```

### 2. Ingest

```bash
archivist ingest
```

Run a dry run first to see what would happen:
```bash
archivist ingest --dry-run
```

### 3. Status

```bash
archivist status
```

## Development

### Running Tests

```bash
python3 -m pytest tests/
```

## License

MIT
