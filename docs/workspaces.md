# Workspaces

## What it is

A workspace is a topic room: its own system prompt, tool packs, color, threads, ideas, and markdown notes. Chat, ideas, and memory search are scoped to the active workspace. Reminders are stored with a workspace slug but listed globally.

## How to use it

### Switch

- Click a workspace in the sidebar
- Send `/switch <slug>` in chat
- Click **Switch workspace** on the suggestion banner
- Turn on **Auto-switch workspace on topic shift** in Settings so a strong keyword match switches before the model runs

### Create

1. Click **+** next to **Workspaces**
2. Fill **Name**, **Slug**, **Description**, **Color**
3. Click **Create**

The slug field is filled from the name (lowercase, `a-z0-9_-`, max 40). The UI always sends `tool_packs: ["core_memory"]`. The server default system prompt is `You are a helpful local assistant. Be concise.` A starter thread titled `{name} chat` is created, and `data/memory/workspaces/<slug>.md` is created if missing.

### Seeded workspaces

On an empty database the app inserts five workspaces:

| Slug | Name | Tool packs | Color |
|------|------|------------|-------|
| `general` | General | `core_memory`, `scheduler`, `math` | `#ff5314` |
| `health` | Health | `health`, `core_memory`, `scheduler` | `#1fdb5f` |
| `philosophy` | Philosophy | `core_memory` | `#c43dff` |
| `plans` | Plans & Ideas | `core_memory`, `scheduler`, `math` | `#ffab00` |
| `finance` | Finance | `finance`, `math`, `core_memory`, `scheduler` | `#1f9dff` |

Each seed also has a description and a system prompt in `app/db.py`. Seeds are inserted only when that slug is missing. Editing a seed row later is not overwritten on restart.

### Topic suggestion

`app/router.py` scores keyword lists. A suggestion needs a best score of at least 2 and a lead of at least 2 over the active workspace. Finance gets an extra boost for phrases like `spent 300`. Custom workspaces are not in the keyword map, so the router never suggests them.

### Rename, delete, change packs (API only)

The UI cannot rename, delete, or edit prompts and packs. Use:

- `PATCH /api/workspaces/{slug}` with `name`, `description`, `system_prompt`, `tool_packs`, `color`, `sort_order`
- `DELETE /api/workspaces/{slug}` — refused if it is the last workspace

Deleting a workspace cascades its threads and messages. The markdown file on disk is left in place. See [HTTP API](api.md).

## Static

- The five seed rows, including prompts and packs
- Keyword lists and scheduler hints in `app/router.py`
- Slug rule: `^[a-z0-9_-]{1,40}$`
- UI create always assigns `core_memory` only
- Default create prompt and color
- Suggestion thresholds (score ≥ 2, lead ≥ 2)

## Dynamic

- Workspaces you create
- Names, colors, prompts, and packs after a PATCH
- Active workspace in the current browser session (starts at `general` on each page load)
- Workspace markdown files
- Auto-switch checkbox (Settings / SQLite)

## What you can do

- Keep separate chats and notes per topic
- Create extra workspaces
- Switch from the sidebar, slash command, or banner
- Opt into automatic switching
- Give a custom workspace more packs through the API so chat can use health, finance, math, or reminders

## What you cannot do

- Rename or delete a workspace from the UI
- Edit a system prompt or tool packs from the UI
- Delete the last remaining workspace
- Get a topic suggestion for a workspace you created (keywords cover only the five seeds)
- Use health or finance tools in Philosophy, or in a new UI workspace, until packs are patched
- Use a slug with spaces, uppercase letters, or more than 40 characters

## Related

- [Threads](threads.md)
- [Tools](tools.md)
- [Chat](chat.md)
- [Ideas and notes](ideas-and-notes.md)
- [HTTP API](api.md)
