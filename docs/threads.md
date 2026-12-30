# Threads

## What it is

A thread is one chat history inside a workspace. Messages, including slash commands and tool rows, are stored on the thread in SQLite. Switching workspaces loads that workspace’s thread list.

## How to use it

- Click a thread title in the sidebar to open it
- Click **+ New Chat** to create a thread titled `New chat` and open Chat
- Send `/new` or `/new Optional title` in the composer
- Send a message when no thread is selected; the server creates one

If a thread is still titled `New chat`, `General chat`, or anything ending in ` chat`, the first non-slash user line (up to 80 characters) becomes the title.

`/new` titles are capped at 120 characters. UI **+ New Chat** always uses `New chat`.

If a workspace has no threads, startup creates `{workspace name} chat`.

### Delete (API only)

The sidebar has no delete control. Use `DELETE /api/threads/{thread_id}`. Messages on that thread are removed with it (`ON DELETE CASCADE`).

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
- Delete a thread through the API

## What you cannot do

- Delete or rename a thread from the UI
- Move a thread to another workspace
- See another workspace’s threads without switching
- Expect slash commands to rename a placeholder title (`/help` leaves `New chat` as-is)

## Related

- [Chat](chat.md)
- [Workspaces](workspaces.md)
- [Slash commands](slash-commands.md)
- [HTTP API](api.md)
