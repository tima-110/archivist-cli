# Initial Concept

Building 'archivist cli', a personal file consolidation and deduplication tool for macOS/Linux to create a single, clean, deduplicated file repository from various sources (Local, Google Drive, Dropbox, FTP, etc.).

---

# Product Guide: archivist cli — Personal File Consolidation Tool

## Problem Statement
The user has over 20 years of files scattered across diverse storage solutions (external drives, local folders, cloud providers like Google Drive and Dropbox, FTP servers, and ZIP archives). This fragmentation makes it difficult to manage, search, and preserve digital assets effectively, often leading to duplication and data rot.

## Goal
The goal is to create a single, clean, and deduplicated file repository. This repository will be built incrementally by running `archivist cli` against multiple sources, consolidating all files into a centralized location with a standardized organization.

## Target Users
Individuals with extensive digital legacies seeking a robust, automated, and cross-platform (macOS/Linux) tool to centralize their personal archives.

## Core Features (Phase 1: Ingestion Engine)
- **Multi-Source Ingestion**: Support for Local Filesystems, Google Drive, Dropbox, iCloud (local sync), and FTP/FTPS.
- **Robust Deduplication**: Content-based deduplication using SHA-256 hashing to ensure each file is stored only once.
- **Automated Organization**: Files are classified and sorted into subfolders by type (Images, Video, Audio, Documents, Code, Archives) and year, determined from metadata (EXIF) or file timestamps.
- **Archive Extraction**: Automatic extraction and ingestion of contents from ZIP and Tar archives.
- **Idempotent Ingestion**: Ingestion is atomic and resumable, allowing the tool to be run multiple times against the same or different sources without creating duplicates or corrupting the repository.
- **Source Cleanup**: Safe, user-confirmed deletion of files from source locations after verified ingestion into the repository.
- **Comprehensive Reporting**: Detailed status reports, duplicate logs, and ingest run summaries via a CLI.

## Vision (Phase 2: AI-Assisted Reorganization)
A future phase will introduce AI-assisted topic reorganization, enabling users to categorize files into semantic topics (e.g., specific jobs, family events) using an interactive agent session to sample metadata and propose organizational structures.

## Design Constraints
- **Reliability First**: Never modify source files during ingestion; only during explicit cleanup.
- **Data Integrity**: Verify every copy with hash comparisons.
- **Resiliency**: Handle network errors with retries and disk full conditions with graceful aborts.
- **Privacy**: Keep secrets and credentials out of logs and separate from main configurations.
