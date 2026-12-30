# Threads

## What it is

A thread is one chat history inside a workspace. Messages, including slash commands and tool rows, are stored on the thread in SQLite. Switching workspaces loads that workspace’s thread list.

## How to use it

- Click a thread title in the sidebar to open it in Chat, from any view
- Click **New chat** to create a thread titled `New chat` and open Chat
- Send `/new` or `/new Optional title` in the composer
- Send a message when no thread is selected; the server creates one

If a thread is still titled `New chat`, `General chat`, or anything ending in ` chat`, the first non-slash user line or `/search` query (up to 80 characters) becomes the title.

`/new` titles are capped at 120 characters. UI **New chat** always uses `New chat`.

If a workspace has no threads, startup creates `{workspace name} chat`.

### Delete

Click the trash icon at the right of a thread in the sidebar, then confirm with **Delete**. **Cancel**, **Escape**, or a click outside the dialog keeps the thread. If you delete the open thread, the most recent remaining thread opens. When none are left, the sidebar shows `No threads yet.` and your next message starts a new thread.

A thread cannot be deleted from the UI while it is receiving a reply. Wait for the reply or stop it first.

The same action is available as `DELETE /api/threads/{thread_id}`. Messages on that thread are removed with it (`ON DELETE CASCADE`). Memories, notes, ideas, reminders, health and finance logs, and tool audit entries are kept.

## Static

- Default titles: `New chat`, `{name} chat`
- Title rewrite rules for placeholder titles
- `/new` title max 120; auto title from a message max 80
- Empty list copy: `No threads yet.`

## Dynamic

- Thread list per workspace, newest `updated_at` first
- Titles after the first user message
- Message history
- Active `threadId` in the browser session

## What you can do

- Keep several conversations in one workspace
- Start a fresh thread without leaving the workspace
- Reopen an older thread and continue
- Delete a thread from the sidebar or through the API

## What you cannot do

- Rename a thread
- Undo deleting a thread
- Move a thread to another workspace
- See another workspace’s threads without switching
- Expect slash commands other than `/search` to rename a placeholder title (`/help` leaves `New chat` as-is)

## Related

- [Chat](chat.md)
- [Workspaces](workspaces.md)
- [Slash commands](slash-commands.md)
- [HTTP API](api.md)
