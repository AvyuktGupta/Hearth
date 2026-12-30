# Ideas and notes

## What it is

**Ideas** are inbox items for the active workspace, stored in SQLite. Status is `inbox`, `active`, or `archived`.

**Notes** are timestamped lines appended to the workspace markdown file and to the daily log. They are not idea rows.

The Ideas & Notes view copy says: `Inbox for the active workspace. Notes also append to the workspace markdown file.`

## How to use it

Open **Ideas & Notes**.

### Ideas

1. Enter **Idea title**
2. Optionally enter **Details**
3. Click **Add idea**

Each card shows title, status, and details. Buttons:

- **Active** — sets status `active`
- **Archive** — sets status `archived`
- **Delete** — removes the idea

The list is the active workspace only (API limit 100).

Other ways to add an idea:

- `/idea <text>` — first line becomes the title (max 200); extra lines become details
- Model tool `save_idea` / `list_ideas` in a workspace with `core_memory`

The UI create form does not set `target_date`. The tool and the ideas API can.

There is no UI button to move an idea back to `inbox`. PATCH `status` through the API if you need that.

### Notes

1. Type in **Append a workspace note**
2. Click **Save note**

The page sends `/note …` through the chat stream. That is a slash command, so the model is not called. The workspace file gains a line like `- 14:05 buy oat milk`, and the daily log gains a `note` line.

You can also send `/note` in Chat, or edit the whole workspace file in the Memory view.

## Static

- Idea statuses: `inbox`, `active`, `archived`
- Title max 200
- Tool details max 2000
- Note line format: `- HH:MM text`
- Empty inbox copy mentions `/idea`

## Dynamic

- Idea rows for the current workspace
- Workspace markdown after notes or Memory saves
- Daily log lines for ideas and notes

## What you can do

- Capture ideas without the model
- Promote or archive ideas from the cards
- Append notes that the model will see (trimmed) on later turns in that workspace
- Ask the model to save or list ideas

## What you cannot do

- See another workspace’s ideas without switching
- Set a target date from the Ideas form
- Return an idea to `inbox` from the UI buttons
- Edit a note line in place; append a new note or rewrite the workspace file in Memory
- Treat notes as idea cards; notes live only in markdown

## Related

- [Memory](memory.md)
- [Workspaces](workspaces.md)
- [Slash commands](slash-commands.md)
- [Data files](data-files.md)
