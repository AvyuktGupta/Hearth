# Reminders

## What it is

Reminders are local due items stored in SQLite. A background loop checks every 30 seconds. When an item is due, the server pushes an event to the browser and, if `winotify` is installed, may show a Windows toast. The language model is not involved in firing.

The Reminders view copy says: `Due items fire locally every 30 seconds. No model is involved.`

## How to use it

### Create in the UI

1. Open **Reminders**
2. Enter a **Title**
3. Enter a time such as `tomorrow 09:00` or `+30m`
4. Choose **Once**, **Daily**, **Weekly**, or **Monthly**
5. Click **Add**

### Create from chat

- Slash: `/remind tomorrow 09:00 | Call the bank` (always one-shot)
- Model tool: `create_reminder` (can set recurrence) when the workspace has the `scheduler` pack

Time formats are listed in [Slash commands](slash-commands.md).

### Cards

Each card shows title, `due_at`, status, and recurrence.

- **Done** — marks `done` (hidden when already `done`)
- **+15m** / **+1h** — snooze (hidden when `done`)
- **Delete** — removes the row

The Reminders badge counts rows whose status is `pending`, `snoozed`, or `fired`.

### What happens when an item is due

The server must be running. Every 30 seconds it loads `pending` or `snoozed` rows with `due_at <= now`.

- Recurrence `daily`, `weekly`, or `monthly`: `due_at` advances, status stays `pending`, a notification still fires
- Recurrence `none`: status becomes `fired`

The browser shows a toast `Reminder: {title}`. If Notification permission is granted, a browser notification appears. Windows toasts run only when the optional `winotify` package is importable; it is not installed by setup.

Monthly recurrence keeps the day of month when possible and clamps to the last day of a shorter month.

### Snooze durations

| Path | Durations |
|------|-----------|
| UI buttons | `+15m`, `+1h` |
| API `POST /api/reminders/{id}/snooze` | `+15m`, `+1h`, `+1d` |
| Tool `snooze_reminder` | `+15m`, `+1h`, `+1d` |

Snooze sets a new `due_at` from now, clears `notified_at`, and leaves the item pending so it can fire again.

### Context

On a chat turn the prompt includes up to five pending or snoozed reminders due by the end of today (`due_at <= today 23:59:59`). Later dates are omitted from that snippet.

## Static

- Tick interval: 30 seconds
- Recurrence values: `none`, `daily`, `weekly`, `monthly`
- Status values: `pending`, `fired`, `snoozed`, `done`
- Snooze literals: `+15m`, `+1h`, `+1d`
- Time parser rules
- SSE keepalive every 20 seconds on `/api/events`
- `winotify` optional and absent from `requirements.txt`

## Dynamic

- Reminder rows, due times, statuses, notes
- Badge count
- Browser notification permission
- Whether the server process is up

## What you can do

- Create one-shot or repeating reminders from the UI
- Create one-shot reminders with `/remind` even when Ollama is down
- Ask the model to create, list, complete, or snooze reminders in a workspace that has `scheduler`
- Mark done, snooze, or delete from the cards
- Receive in-app toasts while the page is open

## What you cannot do

- Fire reminders while the Hearth server is stopped
- Snooze by `+1d` from the UI buttons (use the API, the tool, or wait and use `+1h`)
- Set recurrence with `/remind`
- Edit title, notes, or due time from the Reminders cards (PATCH exists on the API)
- Scope the Reminders list to the active workspace; the list is global
- Rely on Windows Action Center toasts unless you install `winotify`
- Expect the model to invent a due time; dates are parsed in Python

## Related

- [Slash commands](slash-commands.md)
- [Tools](tools.md)
- [Chat](chat.md)
- [HTTP API](api.md)
- [Limits](limits.md)
