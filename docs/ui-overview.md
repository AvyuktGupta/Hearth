# UI overview

## What it is

The Hearth UI is a single-page app served at `/`. HTML, CSS, JavaScript, and fonts live in `static/`. There is no build step and nothing loads from a CDN. Every list, form, and chat turn talks to `/api/*`. The page stores no app state in `localStorage`.

## How to use it

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) after the server is running.

### Top bar

- **☰** — toggles the sidebar on narrow screens (shown at 900px width and below)
- **Workspace** — color dot and name of the active workspace
- **Model pill** — current model tag, or `Model unset`. Click it to open Settings
- **GPU pill** — offload reading. Click it to load or unload the model. See [Status and GPU](status-and-gpu.md)
- **Context pill** — estimated tokens for the last turn versus `NUM_CTX`, for example `0 / 4,096 tok`. Click it to change the context size for the active model
- **Inspector** — opens the [Context Inspector](context-inspector.md)

Status pills refresh every 15 seconds from `GET /api/system/status`.

### Setup banner

Shown when no model is configured. Pick an installed tag and click **Save model**. Copy on the banner changes with Ollama reachability. See [Getting started](getting-started.md).

### Sidebar

- **Search** (or **Ctrl+K**): opens the command palette
- **Workspaces**: click a name to switch. The whole interface takes on that workspace's color. **+** opens the create dialog
- **Threads**: chats in the active workspace. Click a thread to open it in Chat from any view. **New chat** starts a blank thread. The trash icon on a thread deletes it after you confirm
- **Menu**: button at the bottom of the sidebar that shows the reminder count and, when one of its views is open, that view's name. Click it to open the views: **Reminders** (badge with pending/fired/snoozed count), **Ideas & Notes**, **Memory**, **Health Log**, **Finance Log**, **Settings**. The menu closes when you pick a view, click outside it, or press **Escape**

### Command palette

Press **Ctrl+K** anywhere. Type to filter actions, views, workspaces, threads in the active workspace, and slash commands. **Up** and **Down** move, **Enter** runs the row, **Escape** closes it. Choosing a slash command puts it in the composer; it is not sent.

### The fire

The dots behind the composer show what the model is doing. They burn in the workspace color, from a dark tip through the color itself to a near-white core.

| Fire | Meaning |
|------|---------|
| Nearly out | Ollama is unreachable |
| Low embers | No model is loaded |
| Steady flames | The model is loaded |
| Tall and moving | The model is thinking |
| Full blaze | The reply is arriving |

It is drawn on the CPU, so it takes no VRAM from Ollama. It pauses when the tab is hidden or another view is open. If the system asks for reduced motion, it stays still.

### Chat composer

- **Enter** sends
- **Shift+Enter** inserts a new line
- Typing `/` at the start of a single-line message, or clicking **Commands**, opens slash autocomplete. **Up** and **Down** move, **Tab** or **Enter** inserts the command, and a click does the same. The browser does not run the command; the server does
- **Web search** puts `/search` in front of what you typed. It is hidden when web search is off
- **Escape** closes the slash menu
- The arrow button submits
- **Stop** replaces it while a reply is in flight and aborts the request

### Other views

Each view has its own page in this docs set. Forms on those views write through the API and do not call the model. **Back to chat** in the top bar returns to the open thread.

### Toasts and alerts

Toasts appear at the bottom and disappear after about 4.2 seconds. Errors use a red warning icon. Reminder events arrive on `GET /api/events`. On first load the page asks for browser Notification permission if it is still `default`.

### Context Inspector

Slide-over on the right. Empty until a chat turn has built context. Close with **X** or **Escape**.

## Static

- Page title: `Hearth — Local Assistant`
- View names, form labels, placeholders, and empty-state copy in `static/index.html`
- Slash autocomplete list in `static/app.js` (hints only)
- Default client state: workspace `general`, finance period `month`
- New-workspace modal default color `#ff5314`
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
- Load or unload the model from the GPU pill

## What you cannot do

- Use the UI as a static file open — `boot()` needs the API
- Rename or delete a workspace from the UI (those routes exist; see [HTTP API](api.md))
- Edit a workspace system prompt or tool packs from the UI
- View or edit daily markdown logs in the UI
- Persist UI preferences in the browser; Settings overrides live in SQLite

## Related

- [Chat](chat.md)
- [Workspaces](workspaces.md)
- [Threads](threads.md)
- [Settings](settings.md)
- [Limits](limits.md)
