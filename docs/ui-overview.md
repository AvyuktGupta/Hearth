# UI overview

## What it is

The Hearth UI is a single-page app served at `/`. HTML, CSS, and JavaScript live in `static/`. Every list, form, and chat turn talks to `/api/*`. The page stores no app state in `localStorage`.

## How to use it

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) after the server is running.

### Top bar

- **☰** — toggles the sidebar on narrow screens (shown at 900px width and below)
- **Workspace** — color dot and name of the active workspace
- **Model pill** — current model tag, or `Model unset`. Click it to open Settings
- **GPU pill** — offload reading. See [Status and GPU](status-and-gpu.md)
- **Context pill** — estimated tokens for the last turn versus `NUM_CTX`, for example `0 / 4,096 tok`
- **Inspector** — opens the [Context Inspector](context-inspector.md)

Status pills refresh every 15 seconds from `GET /api/system/status`.

### Setup banner

Shown when no model is configured. Pick an installed tag and click **Save model**. Copy on the banner changes with Ollama reachability. See [Getting started](getting-started.md).

### Sidebar

- **Workspaces** — click a name to switch. **+ New** opens the create modal
- **Threads** — chats in the active workspace. **+ New Chat** starts a blank thread
- Views: **Chat**, **Reminders** (badge with pending/fired/snoozed count), **Ideas & Notes**, **Memory**, **Health Log**, **Finance Log**, **Settings**

### Chat composer

Placeholder: `Message this workspace…  Enter to send, Shift+Enter for a new line, / for commands`

- **Enter** sends
- **Shift+Enter** inserts a new line
- Typing `/` at the start of a single-line message opens slash autocomplete. Clicking a row inserts the command text. The browser does not run the command; the server does
- **Escape** closes the slash menu
- **Send** submits
- **Stop** appears while a stream is in flight and aborts the request

### Other views

Each view has its own page in this docs set. Forms on those views write through the API and do not call the model.

### Toasts and alerts

Toasts appear at the bottom and disappear after about 4.2 seconds. Errors use a red left border. Reminder events arrive on `GET /api/events`. On first load the page asks for browser Notification permission if it is still `default`.

### Context Inspector

Slide-over on the right. Empty until a chat turn has built context. Close with **✕**.

## Static

- Page title: `Hearth — Local Assistant`
- View names, form labels, placeholders, and empty-state copy in `static/index.html`
- Slash autocomplete list in `static/app.js` (hints only)
- Default client state: workspace `general`, finance period `month`
- New-workspace modal default color `#6ea8fe`
- No `localStorage` keys

## Dynamic

- Workspace list, thread list, messages, reminders, ideas, memories, health rows, finance rows
- Status pills and setup banner
- Inspector contents after a turn
- Reminder badge count
- Toast text

## What you can do

- Use every CRUD view with the backend up, even if Ollama is down
- Switch views without losing the active workspace
- Stop a streaming reply
- Open Settings from the model pill

## What you cannot do

- Use the UI as a static file open — `boot()` needs the API
- Delete a thread or rename/delete a workspace from the UI (those routes exist; see [HTTP API](api.md))
- Edit a workspace system prompt or tool packs from the UI
- View or edit daily markdown logs in the UI
- Persist UI preferences in the browser; Settings overrides live in SQLite

## Related

- [Chat](chat.md)
- [Workspaces](workspaces.md)
- [Threads](threads.md)
- [Settings](settings.md)
- [Limits](limits.md)
