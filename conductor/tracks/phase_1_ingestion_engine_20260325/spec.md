# Track Specification: Build Phase 1 Ingestion Engine

## Overview
This track focuses on the complete implementation of Phase 1 of the `archivist cli` tool: a robust, content-addressable ingestion engine that centralizes and deduplicates files from various sources into a standardized repository.

## Requirements
- **Content-Based Deduplication**: Use SHA-256 to ensure only unique files are stored.
- **Multi-Source Support**: Implement ingestion from Local, Google Drive, Dropbox, iCloud (local), and FTP/FTPS.
- **Safe Ingestion**: Implement an atomic copy-hash-verify-record loop.
- **Automated Organization**: Sort files by type and year into a standardized directory structure.
- **Database Index**: Track all files, hashes, and ingestion metadata in a SQLite database.
- **Configurable CLI**: Support named sources and persistent configuration via TOML.

## Architecture
- **Language**: Python 3.11+
- **Database**: SQLite (stdlib `sqlite3`)
- **CLI Framework**: Typer & Rich
- **Core Modules**:
  - `hasher.py`: Streaming SHA-256.
  - `classifier.py`: Destination path logic.
  - `ingestor.py`: Core atomic ingestion loop.
  - `sources/`: Abstract and specific source implementations.
  - `db.py`: Database operations.
- **Configuration**: `tomllib` (read) and `tomli-w` (write).

## Deliverables
- Fully functional `archivist cli` with `ingest`, `status`, and `cleanup` commands.
- Comprehensive test suite covering deduplication, organization, and error handling.
- Documentation for setup and source configuration.
