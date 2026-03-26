# Technology Stack: archivist cli

## Core Language & Runtime
- **Python 3.11+**: Leverages modern features like `tomllib` and `pathlib` for robust file and config handling.

## CLI & User Interface
- **Typer**: CLI framework for creating easy-to-use commands and flags.
- **Rich**: Provides terminal formatting, progress bars, and rich text output for a high-quality interactive experience.

## Database & Persistence
- **SQLite**: Using the standard library `sqlite3` module. Simple, reliable, and requires no external server, making it ideal for a local file repository index.

## Configuration
- **TOML**: For configuration files.
  - `tomllib`: (Standard Library) For reading configuration.
  - `tomli-w`: For writing configuration files.

## Third-Party Libraries
- **Cloud & Network**:
  - `google-api-python-client` & `google-auth-oauthlib`: Google Drive API integration.
  - `dropbox`: Dropbox Python SDK.
  - `ftplib`: (Standard Library) For FTP/FTPS source support.
- **File & Metadata**:
  - `pathlib`: (Standard Library) For robust cross-platform path handling.
  - `hashlib`: (Standard Library) For streaming SHA-256 file hashing.
  - `zipfile` & `tarfile`: (Standard Library) For archive extraction.
  - `pillow`: For EXIF date extraction from images.
  - `python-magic`: For accurate file type detection (cross-platform).

## Development & Testing
- **pytest**: Framework for unit and integration testing.
