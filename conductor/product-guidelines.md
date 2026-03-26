# Product Guidelines: archivist cli

## CLI Personality & Tone
- **Interactive Mode**: Informative and encouraging. Use Rich formatting, progress bars, and clear status updates to provide a high-quality terminal experience.
- **Non-Interactive Mode**: Minimalist and script-friendly. Support an output mode (e.g., via flags like `--quiet` or detecting TTY) that provides only essential data for piping and automation.

## Branding & Naming
- **Action-Oriented**: Command names should clearly describe the action being performed (e.g., `ingest`, `cleanup`, `status`).
- **Consistency**: Maintain a consistent naming pattern across all subcommands and flags.

## UX Principles
- **Transparency & Safety**:
  - Provide a `--dry-run` flag for all commands that modify the repository or source files.
  - Require explicit confirmation (`--confirm`) for destructive actions like `cleanup`.
  - Always verify file integrity using SHA-256 after ingestion.
  - Log all actions and errors for auditability.
- **Accessibility & Portability**:
  - Ensure all paths are handled using `pathlib` for cross-platform (macOS/Linux) compatibility.
  - Provide clear, descriptive error messages that explain both the problem and potential solutions.
  - Detect and handle common issues like missing credentials or network timeouts gracefully.

## Documentation & Prose Style
- **Technical & Explicit**: Documentation should be detailed, providing comprehensive explanations of how the tool works, its configuration options, and the reasoning behind architectural decisions.
- **Clear Examples**: Include practical code examples for config files, CLI commands, and OAuth setup.
- **Help Text**: Ensure every command and flag has a descriptive help string that explains its purpose and usage.
