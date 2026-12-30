# Memory

## What it is

Memory has three layers:

1. **SQLite memories** — short facts with optional tags, pin, and workspace or global scope. Search uses FTS5 keyword matching.
2. **PROFILE.md** — a markdown profile injected into every chat prompt (trimmed).
3. **Workspace notes** — `data/memory/workspaces/<slug>.md`, injected for the active workspace (trimmed).

A fourth file, the daily log, is append-only on disk. See [Data files](data-files.md).

Semantic search is a stub. Turning `SEMANTIC_SEARCH_ENABLED` on still returns no semantic hits.

## How to use it

Open **Memory**.

### Search and save facts

- **Search memories** + **Search** runs FTS against the active workspace plus global rows
- Leave the query empty to list recent memories for this workspace plus global
- **Save a memory to this workspace** + **Save** stores a workspace-scoped fact
- **Delete** on a card removes that row

Cards show the workspace slug, or `global` when the row has no workspace.

`/remember <text>` saves to the current workspace with empty tags and `pinned=0`.

The model can call `save_memory`, `search_memory`, and `list_pinned_memories` in any workspace that has `core_memory` (all seeds and new UI workspaces do).

### Profile and workspace notes

- Edit **PROFILE.md** and click **Save profile**
- Edit **Workspace notes** and click **Save workspace notes**

The starter profile is:

```markdown
# Profile

## Name

## Preferences

## Goals

## Notes
```

A new workspace file starts as `# {slug}` plus a blank line.

`/note <text>` and the Ideas **Save note** field append `- HH:MM text` rather than replacing the file. The Memory editors replace the whole file.

### How memories reach the model

On a chat turn the server FTS-searches your message (up to 5 hits), prefers the active workspace, then global, then pinned. Hits are injected under `Relevant memories` until the memory token budget is used. Profile and workspace files are trimmed to their budgets (about 120 and 200 tokens at `NUM_CTX=4096`, scaled if you raise `NUM_CTX`).

FTS queries keep at most 12 tokens of length 2 or more, strip special operators, and OR the tokens. If the query sanitizes to nothing, search falls back to recent rows.

## Static

- PROFILE template headings
- FTS5 table, porter tokenizer, sanitizer (12 tokens, min length 2)
- Ranking boosts: same workspace, global, pinned
- Context injection limits
- Memory API content max 4000; tool `save_memory` content max 2000
- Allowlisted memory files: `PROFILE.md`, `workspaces/{slug}.md`, or `{slug}.md`
- Semantic index always returns `[]`

## Dynamic

- Memory rows, tags, pins
- PROFILE.md and workspace markdown contents
- Daily log lines written when a memory is saved
- Search results

## What you can do

- Save, search, and delete facts from the Memory view
- Save a fact with `/remember` without the model
- Ask the model to save, search, or list pinned memories
- Edit the profile and workspace notes that the model will see on the next turn
- Store a global memory through the API (`workspace_slug: null`) or the `save_memory` tool (`global_memory: true`)

## What you cannot do

- Pin a memory, add tags, or mark it global from the Memory view (the add form only sends content for the current workspace)
- Edit a memory in place; delete and save a new one
- Search by meaning; FTS is keyword-only, and semantic search is unimplemented
- View or edit daily logs in the UI
- Read arbitrary files through the memory-file API; only the allowlist works
- Expect the full PROFILE.md or workspace file in the prompt when it exceeds the trim budget

## Related

- [Ideas and notes](ideas-and-notes.md)
- [Data files](data-files.md)
- [Context Inspector](context-inspector.md)
- [Chat](chat.md)
- [Tools](tools.md)
