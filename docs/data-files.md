# Data files

## What it is

Runtime state lives under `data/` (or `DATA_DIR` if set). Git ignores `data/`, `.env`, and SQLite files. The app creates missing folders and a blank profile on startup.

## How to use it

You usually do not edit these files by hand. The UI and tools write them. You can open them in an editor while the app is stopped, or edit PROFILE and workspace notes in the Memory view while it is running.

### Layout

```text
data/
  assistant.db          SQLite (WAL)
  assistant.db-wal
  assistant.db-shm
  memory/
    PROFILE.md
    workspaces/
      <slug>.md
    daily/
      YYYY-MM-DD.md
```

### SQLite (`data/assistant.db`)

Tables: `workspaces`, `threads`, `messages`, `memories`, `ideas`, `reminders`, `health_logs`, `finance_logs`, `tool_audit_log`, `settings`, plus FTS5 `memories_fts`.

`messages.thinking_json` holds the thinking and other side output for a reply. The column is added to older databases on startup.

Foreign keys are on. Deleting a workspace deletes its threads; deleting a thread deletes its messages.

The five seed workspaces are inserted only when their slug is missing.

### PROFILE.md

Created from the blank template if missing. Edited in Memory → **Save profile**, or with `PUT /api/memory-files/PROFILE.md`. Injected into every chat prompt after trimming.

### Workspace markdown

Created as `# {slug}` on first access or workspace create. Written by:

- Memory → **Save workspace notes** (replaces the file)
- `/note` and Ideas **Save note** (appends `- HH:MM text`)

Injected into chat for the active workspace after trimming.

### Daily logs

Created on the first append of the day. Lines look like:

```text
- 05:30 [general] memory: …
- 05:30 [general] idea: …
- 14:05 [health] note: …
```

Kinds written today: `memory`, `idea`, `note`. Global memories use `[global]`. There is no UI and no HTTP route to read or edit daily files.

### What is safe to delete

- Deleting `data/assistant.db` (with the server stopped) resets structured data. The next start recreates schema and seeds.
- Deleting markdown files: PROFILE is recreated blank if missing; a workspace file is recreated as `# {slug}` on next access.
- Daily files are not recreated until the next memory, idea, or note append.

Stop the server before copying or replacing the database so WAL files stay consistent.

## Static

- Directory layout and file names
- PROFILE template
- Daily line format
- Gitignore of `data/`
- Allowlisted memory-file API paths

## Dynamic

- Every table row
- PROFILE and workspace markdown contents
- Daily files as you save memories, ideas, and notes
- SQLite settings overrides

## What you can do

- Back up `data/` while the server is stopped
- Edit PROFILE.md or a workspace file on disk
- Point `DATA_DIR` at another directory
- Inspect the database with any SQLite client

## What you cannot do

- Browse daily logs in the UI
- Ask the memory-file API for a daily file or a path outside the allowlist
- Expect git to version your chats and logs (`data/` is ignored)
- Rely on workspace DELETE to remove `workspaces/<slug>.md`

## Related

- [Memory](memory.md)
- [Ideas and notes](ideas-and-notes.md)
- [Configuration](configuration.md)
- [HTTP API](api.md)
- [Getting started](getting-started.md)
