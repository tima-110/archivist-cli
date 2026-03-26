# Implementation Plan: Build Phase 1 Ingestion Engine

This plan covers the robust implementation of the archivist cli ingestion engine.

## Phase 1: Infrastructure
Goal: Set up the database schema, configuration system, and basic CLI scaffold.

- [ ] **Task 1: Database Schema & `db.py`**
    - [ ] Write tests for schema creation and basic CRUD operations.
    - [ ] Implement SQLite schema and `db.py` module.
- [ ] **Task 2: Configuration Loading & Validation**
    - [ ] Write tests for TOML parsing and validation of required fields.
    - [ ] Implement `config.py` using `tomllib` and `tomli-w`.
- [ ] **Task 3: CLI Scaffold & `main.py`**
    - [ ] Write tests for basic Typer command structure.
    - [ ] Implement CLI entry point with `status` and `sources list` stubs.
- [ ] **Task: Conductor - User Manual Verification 'Phase 1: Infrastructure' (Protocol in workflow.md)**

## Phase 2: Core Ingestion Logic
Goal: Implement the streaming hasher, path classifier, and the atomic ingestion loop.

- [ ] **Task 1: Streaming Hasher (`hasher.py`)**
    - [ ] Write tests for SHA-256 hashing of files in 64KB chunks.
    - [ ] Implement `hasher.py`.
- [ ] **Task 2: File Classifier (`classifier.py`)**
    - [ ] Write tests for destination path determination from metadata (EXIF/mtime).
    - [ ] Implement `classifier.py` with `type_year` layout logic.
- [ ] **Task 3: Ingestor Core (`ingestor.py`)**
    - [ ] Write tests for the atomic copy-hash-verify-record loop.
    - [ ] Implement `ingestor.py` with idempotent logic.
- [ ] **Task: Conductor - User Manual Verification 'Phase 2: Core Ingestion Logic' (Protocol in workflow.md)**

## Phase 3: Initial Source Implementations
Goal: Implement local filesystem, iCloud, and archive extraction sources.

- [ ] **Task 1: Base Source Class & Local Source (`sources/local.py`)**
    - [ ] Write tests for recursive directory walking and exclusion pattern matching.
    - [ ] Implement `sources/base.py` and `sources/local.py`.
- [ ] **Task 2: iCloud Source (`sources/icloud.py`)**
    - [ ] Write tests for detecting and skipping iCloud stub files.
    - [ ] Implement `sources/icloud.py` (extension of local source).
- [ ] **Task 3: Archive Source (`sources/archive.py`)**
    - [ ] Write tests for ZIP/Tar extraction and virtual source presentation.
    - [ ] Implement `sources/archive.py`.
- [ ] **Task: Conductor - User Manual Verification 'Phase 3: Initial Source Implementations' (Protocol in workflow.md)**

## Phase 4: Network Source Implementations
Goal: Implement FTP, Dropbox, and Google Drive sources.

- [ ] **Task 1: FTP Source (`sources/ftp.py`)**
    - [ ] Write tests for FTP/FTPS directory listing and streaming downloads.
    - [ ] Implement `sources/ftp.py`.
- [ ] **Task 2: Dropbox Source (`sources/dropbox.py`)**
    - [ ] Write tests for Dropbox SDK integration and pagination.
    - [ ] Implement `sources/dropbox.py`.
- [ ] **Task 3: Google Drive Source (`sources/gdrive.py`)**
    - [ ] Write tests for Google Drive API v3 integration and OAuth token handling.
    - [ ] Implement `sources/gdrive.py`.
- [ ] **Task: Conductor - User Manual Verification 'Phase 4: Network Source Implementations' (Protocol in workflow.md)**

## Phase 5: Maintenance & Export Commands
Goal: Implement cleanup, deduplication reporting, and database export.

- [ ] **Task 1: Cleanup Commands (`flag-cleanup`, `cleanup`)**
    - [ ] Write tests for safe, verified source file deletion.
    - [ ] Implement cleanup logic for local sources.
- [ ] **Task 2: Deduplication & Export Commands**
    - [ ] Write tests for duplicate reporting and JSON database export.
    - [ ] Implement `duplicates` and `db export` commands.
- [ ] **Task 3: Final Polishing & Documentation**
    - [ ] Update README with setup instructions and source-specific guides.
    - [ ] Perform a final audit of all error handling and log security.
- [ ] **Task: Conductor - User Manual Verification 'Phase 5: Maintenance & Export Commands' (Protocol in workflow.md)**
