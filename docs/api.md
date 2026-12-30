# HTTP API

## What it is

The FastAPI app serves the UI and a JSON API under `/api`. The browser uses this API for every feature. Some routes exist only for API clients: workspace patch/delete, extra snooze duration, optional log days, and settings fields the form does not send.

The server is meant to run on localhost. Write methods (`POST`, `PUT`, `PATCH`, `DELETE`) are rejected with 403 when `Sec-Fetch-Site` is present and is not `same-origin` or `none`.

OpenAPI docs are available from FastAPI at `/docs` while the server is running.

## How to use it

Base URL: `http://127.0.0.1:8000`

JSON bodies use `Content-Type: application/json`. Examples below use `curl`.

### UI and static

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/` | `index.html` |
| GET | `/static/*` | CSS and JS |

### Health, status, settings, debug

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/health` | App ok flag, provider health, local time |
| GET | `/api/system/status` | Pills: model, GPU, `NUM_CTX`, setup flag |
| POST | `/api/system/model/load` | Load the configured Ollama model without generating text. Returns the new status |
| POST | `/api/system/model/unload` | Unload optional `{"model": "<tag>"}`, or the model shown in status. Returns the new status |
| GET | `/api/settings` | Current settings subset |
| POST | `/api/settings` | Persist allowed overrides |
| GET | `/api/audit-logs?limit=` | Tool audit, default 50, max 200 |
| GET | `/api/context/limits` | `model`, `min`, `max`, `known`, `default`, `num_ctx` for the active model or `?model=<tag>` |
| GET | `/api/context/last` | Last model-turn debug object, or `{}` |

`POST /api/settings` fields: `ollama_model`, `ollama_base_url`, `num_ctx`, `auto_switch_workspace`, `ollama_disable_think`, `show_thinking`, `enable_web_search`, `llm_provider`. `num_ctx` is saved for the target model and must fall inside its range, otherwise the API returns 400. `/api/system/status` also reports `ctx_min`, `ctx_max`, `ctx_max_known`, and `can_toggle_model`.

The load and unload routes return 400 when no model is configured or the provider is not Ollama, 409 during a reply or another load or unload, and 502 when Ollama fails. Unloading a model that is not loaded succeeds without doing anything.

### Workspaces and threads

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/workspaces` | List, including `tool_packs` and `active_tools` |
| POST | `/api/workspaces` | Create |
| PATCH | `/api/workspaces/{slug}` | Update name, description, prompt, packs, color, sort |
| DELETE | `/api/workspaces/{slug}` | Delete unless it is the last workspace |
| GET | `/api/threads?workspace=` | Threads in one workspace |
| POST | `/api/threads` | Create (`workspace_slug`, optional `title`) |
| DELETE | `/api/threads/{id}` | Delete thread and its messages |
| GET | `/api/threads/{id}/messages` | Full history including tool rows |

Create workspace body: `slug`, `name`, optional `description`, `system_prompt`, `tool_packs`, `color`. Defaults: prompt `You are a helpful local assistant. Be concise.`, packs `["core_memory"]`, color `#6ea8fe`.

UI-missing workspace update:

```bash
curl -X PATCH http://127.0.0.1:8000/api/workspaces/journal -H "Content-Type: application/json" -d "{\"tool_packs\": [\"core_memory\", \"scheduler\", \"math\"], \"system_prompt\": \"You are a journal assistant. Be concise.\"}"
```

Thread delete:

```bash
curl -X DELETE http://127.0.0.1:8000/api/threads/3
```

### Chat

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/chat` | One turn, full JSON reply |
| POST | `/api/chat/stream` | SSE: `meta`, optional `thinking` and `thinking_sync`, optional `tools`, `token`, `done` |

Body: `{ "message": "...", "workspace_slug": "general", "thread_id": null }`. Message length 1–8000.

Slash messages return `"slash": true` and skip the model. A valid `/search` runs as a normal chat turn instead. While a search runs, the stream sends `status` events whose `content` is the label to show, or empty when done.

Model replies and stored messages include `thinking`, a list of `{ "kind", "text", "label"? }` blocks. `kind` is `thinking`, `interim` (text written with a tool call), `other`, or `note`. During a stream, `thinking` events carry a text chunk in `content` and `thinking_sync` events replace the list so far.

### Memories and markdown

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/memories?workspace=&limit=` | List; with workspace, includes global rows |
| POST | `/api/memories` | Create; `workspace_slug` null means global |
| DELETE | `/api/memories/{id}` | Delete |
| GET | `/api/memories/search?q=&workspace=` | FTS, server limit 20 |
| GET | `/api/memories/graph?workspace=` | `nodes`, `links`, and counts for the Memory page; without workspace, covers everything |
| GET | `/api/memory-files/{name}` | `PROFILE.md` or workspace markdown |
| PUT | `/api/memory-files/{name}` | Replace file, content max 100000 |

Memory create: `content` 1–4000, optional `tags`, `pinned`, `workspace_slug`.

### Ideas

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/ideas?workspace=&status=` | List, max 100 |
| POST | `/api/ideas` | Create |
| PATCH | `/api/ideas/{id}` | Title, details, status, target_date |
| DELETE | `/api/ideas/{id}` | Delete |

### Reminders

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/reminders?status=` | List plus `pending_count` |
| POST | `/api/reminders` | Create with `when` or `due_at` |
| PATCH | `/api/reminders/{id}` | Edit fields the UI cards cannot |
| DELETE | `/api/reminders/{id}` | Delete |
| POST | `/api/reminders/{id}/snooze` | Body `{ "duration": "+15m" \| "+1h" \| "+1d" }` |
| POST | `/api/reminders/{id}/done` | Mark done |

UI-missing one-day snooze:

```bash
curl -X POST http://127.0.0.1:8000/api/reminders/1/snooze -H "Content-Type: application/json" -d "{\"duration\": \"+1d\"}"
```

### Health and finance

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/health-logs?day=` | Defaults to today |
| POST | `/api/health-logs` | Optional `day` |
| DELETE | `/api/health-logs/{id}` | Delete |
| GET | `/api/health-logs/summary?day=` | Python totals |
| GET | `/api/finance-logs?period=` | `day`, `month` (default), or `all` |
| POST | `/api/finance-logs` | Optional `currency` and `day` |
| DELETE | `/api/finance-logs/{id}` | Delete |
| GET | `/api/finance-logs/summary?period=` | Decimal totals |

### Events

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/api/events` | SSE: `hello`, reminder events, keepalive comments every 20s |

## Static

- Route table and Pydantic limits
- Cross-site write block
- Default chat workspace `general`
- Snooze duration literals

## Dynamic

- All stored rows and files
- Stream tokens
- SSE reminder events
- `LAST_CONTEXT`

## What you can do

- Drive every UI feature from HTTP
- Do the UI-missing jobs: patch/delete workspaces, snooze `+1d`, log health/finance on another day, pin or globalize a memory, set idea `target_date`, switch `llm_provider`
- Subscribe to reminder events

## What you cannot do

- Call the API from another site’s browser page for writes (cross-site writes are blocked)
- Read daily markdown through `/api/memory-files/`
- Upload a model or trigger `ollama pull`
- Authenticate users; there is no login
- Change `OPENAI_COMPAT_*` or `DATA_DIR` through `/api/settings`
- Treat `/docs` as a substitute for these how-to pages; it lists schemas, not product limits

## Related

- [Limits](limits.md)
- [Workspaces](workspaces.md)
- [Threads](threads.md)
- [Reminders](reminders.md)
- [Settings](settings.md)
- [Configuration](configuration.md)
