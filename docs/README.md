# Hearth how-to

Hearth is a local personal assistant. The language model runs in Ollama (or an OpenAI-compatible server). Python handles storage, math, dates, reminders, health totals, finance totals, and the browser UI.

These pages explain every feature the app offers: how to use it, what is shipped and fixed, what you or the app can change at runtime, and where the limits are.

Start with [Getting started](getting-started.md) if the app is not running yet. After that, use the index below.

## How to read these pages

Each feature page uses the same sections:

- **What it is** — the feature in one paragraph
- **How to use it** — browser UI, slash commands, chat tools, and API when the UI cannot do the job
- **Static** — seeds, hardcoded lists, defaults, and shipped copy
- **Dynamic** — data and settings that change while you use the app
- **What you can do**
- **What you cannot do**
- **Related** — nearby pages

**Static** means the value is in source, HTML, or a seed that the app ships with. You change it by editing code, `.env`, or (where allowed) an API call.

**Dynamic** means the value lives in SQLite, markdown under `data/memory/`, or a live status poll. Using the app changes it.

Four ways to act on a feature:

| Path | Needs the model? | Typical use |
|------|------------------|-------------|
| Browser UI | No, except sending a normal chat message | Forms, lists, Settings |
| Slash command in chat | No, except `/search` | `/help`, `/remind`, `/calc`, `/switch` |
| Chat tools | Yes — the model must call them | “Log lunch”, “remind me tomorrow” |
| HTTP API | No | Actions the UI does not expose |

Slash commands and CRUD views work with the backend running even when Ollama is down or no model is selected. A normal chat reply needs a configured, reachable model.

## Feature index

| Page | Covers |
|------|--------|
| [Getting started](getting-started.md) | Setup, run, first model, GPU check, smoke tests |
| [UI overview](ui-overview.md) | Shell, views, keyboard, toasts |
| [Chat](chat.md) | Streaming replies, tool loop, suggestion banner |
| [Workspaces](workspaces.md) | Seeded topics, create, switch, auto-switch |
| [Threads](threads.md) | Per-workspace chats |
| [Slash commands](slash-commands.md) | All 11 commands and reminder time formats |
| [Tools](tools.md) | Packs, 17 tools, schema cap, audit log |
| [Web search](web-search.md) | `/search`, automatic lookups, providers, privacy |
| [Reminders](reminders.md) | Create, fire, snooze, recurrence, alerts |
| [Memory](memory.md) | Memory graph, FTS facts, PROFILE.md, workspace notes |
| [Ideas and notes](ideas-and-notes.md) | Idea inbox and `/note` |
| [Health log](health.md) | Meals, drinks, activity, Python totals |
| [Finance log](finance.md) | Income, expense, saving, planned, Decimal totals |
| [Settings](settings.md) | Fields the Settings view actually saves |
| [Context Inspector](context-inspector.md) | Token budget for the last turn |
| [Status and GPU](status-and-gpu.md) | Model pill, GPU pill, `/status` |
| [Configuration](configuration.md) | `.env`, SQLite overrides, OpenAI-compat |
| [Data files](data-files.md) | SQLite and markdown on disk |
| [HTTP API](api.md) | Every route, including UI-missing actions |
| [Limits](limits.md) | Global can / cannot |

## What works without a model

With `.\run.ps1` (or uvicorn) running:

- Slash commands in chat
- Reminders, ideas, memory, health, and finance views
- Workspace create and switch
- Settings save (model tag, URL, `NUM_CTX`, checkboxes)
- Reminder toasts over `/api/events`

A normal chat message without a selected model stores a reply that tells you to open Settings. `/status` still queries the provider.

## Related

- Project overview and install commands: [../README.md](../README.md)
- Global limits: [limits.md](limits.md)
