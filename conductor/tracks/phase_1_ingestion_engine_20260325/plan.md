# Implementation Plan: Build Phase 1 Ingestion Engine [checkpoint: complete]

This plan covers the robust implementation of the archivist ingestion engine.

## Phase 1: Infrastructure [checkpoint: complete]
Goal: Set up the database schema, configuration system, and basic CLI scaffold.

- [x] **Task 1: Database Schema & `db.py`**
    - [x] Write tests for schema creation and basic CRUD operations.
    - [x] Implement SQLite schema and `db.py` module.
- [x] **Task 2: Configuration Loading & Validation**
    - [x] Write tests for TOML parsing and validation of required fields.
    - [x] Implement `config.py` using `tomllib` and `tomli-w`.
- [x] **Task 3: CLI Scaffold & `main.py`**
    - [x] Write tests for basic Typer command structure.
    - [x] Implement CLI entry point with `status` and `sources list` stubs.
- [x] **Task: Conductor - User Manual Verification 'Phase 1: Infrastructure' (Protocol in workflow.md)**

## Phase 2: Core Ingestion Logic [checkpoint: complete]
Goal: Implement the streaming hasher, path classifier, and the atomic ingestion loop.

- [x] **Task 1: Streaming Hasher (`hasher.py`)**
    - [x] Write tests for SHA-256 hashing of files in 64KB chunks.
    - [x] Implement `hasher.py`.
- [x] **Task 2: File Classifier (`classifier.py`)**
    - [x] Write tests for destination path determination from metadata (EXIF/mtime).
    - [x] Implement `classifier.py` with `type_year` layout logic.
- [x] **Task 3: Ingestor Core (`ingestor.py`)**
    - [x] Write tests for the atomic copy-hash-verify-record loop.
    - [x] Implement `ingestor.py` with idempotent logic.
- [x] **Task: Conductor - User Manual Verification 'Phase 2: Core Ingestion Logic' (Protocol in workflow.md)**

## Phase 3: Initial Source Implementations [checkpoint: complete]
Goal: Implement local filesystem, iCloud, and archive extraction sources.

- [x] **Task 1: Base Source Class & Local Source (`sources/local.py`)**
    - [x] Write tests for recursive directory walking and exclusion pattern matching.
    - [x] Implement `sources/base.py` and `sources/local.py`.
- [x] **Task 2: iCloud Source (`sources/icloud.py`)**
    - [x] Write tests for detecting and skipping iCloud stub files.
    - [x] Implement `sources/icloud.py` (extension of local source).
- [x] **Task 3: Archive Source (`sources/archive.py`)**
    - [x] Write tests for ZIP/Tar extraction and virtual source presentation.
    - [x] Implement `sources/archive.py`.
- [x] **Task: Conductor - User Manual Verification 'Phase 3: Initial Source Implementations' (Protocol in workflow.md)**

## Phase 4: Network Source Implementations [checkpoint: complete]
Goal: Implement FTP, Dropbox, and Google Drive sources.

- [x] **Task 1: FTP Source (`sources/ftp.py`)**
    - [x] Write tests for FTP/FTPS directory listing and streaming downloads.
    - [x] Implement `sources/ftp.py`.
- [x] **Task 2: Dropbox Source (`sources/dropbox.py`)**
    - [x] Write tests for Dropbox SDK integration and pagination.
    - [x] Implement `sources/dropbox.py`.
- [x] **Task 3: Google Drive Source (`sources/gdrive.py`)**
    - [x] Write tests for Google Drive API v3 integration and OAuth token handling.
    - [x] Implement `sources/gdrive.py`.
- [x] **Task: Conductor - User Manual Verification 'Phase 4: Network Source Implementations' (Protocol in workflow.md)**

## Phase 5: Maintenance & Export Commands [checkpoint: complete]
Goal: Implement cleanup, deduplication reporting, and database export.

- [x] **Task 1: Cleanup Commands (`flag-cleanup`, `cleanup`)**
    - [x] Write tests for safe, verified source file deletion.
    - [x] Implement cleanup logic for local sources.
- [x] **Task 2: Deduplication & Export Commands**
    - [x] Write tests for duplicate reporting and JSON database export.
    - [x] Implement `duplicates` and `db export` commands.
- [x] **Task 3: Final Polishing & Documentation**
    - [x] Update README with setup instructions and source-specific guides.
    - [x] Perform a final audit of all error handling and log security.
- [x] **Task: Conductor - User Manual Verification 'Phase 5: Maintenance & Export Commands' (Protocol in workflow.md)**
