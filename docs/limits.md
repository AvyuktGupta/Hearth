# Limits

## What it is

This page collects what Hearth can do as a whole and where the product stops. Feature pages repeat the limits that belong to that feature.

## How to use it

Read this after [Getting started](getting-started.md) if you need a single can / cannot list. Use the feature pages for steps.

## What you can do

- Run a local chat UI on `127.0.0.1` with Ollama or an OpenAI-compatible server
- Keep five seeded workspaces and create more
- Chat with a token-budgeted prompt and a capped tool loop
- Use slash commands and CRUD views with no model loaded
- Search the web with `/search` or let the model search on its own
- Store memories, ideas, notes, reminders, health rows, and finance rows on this machine
- Get exact health and finance totals from Python
- See GPU offload for Ollama, load or unload its model by hand, and inspect the last prompt budget
- Override a few settings from the UI; change the rest in `.env`
- Drive UI-missing actions through the HTTP API
- Stay offline after the model is already installed

## What you cannot do

### Model and hardware

- Download or pull a model from setup or the app
- Run chat completions without a configured, reachable provider
- Force 100% GPU from software; you can only change model or `NUM_CTX`
- Use a CPU embedding stack or voice input/output
- Get GPU offload numbers from the OpenAI-compat provider

### Background work

- Summarize old chats in the background
- Fire reminders while the server is stopped
- Call the model from reminders, forms, or slash commands other than `/search` ( `/status` only checks provider health)

### Search and network

- Search the web more than twice in one turn, or change local data in the same turn after a search. See [Web search](web-search.md)
- Search memories by meaning: `SEMANTIC_SEARCH_ENABLED=true` still uses a no-op index
- Bind a public multi-user service with accounts; there is no auth, and writes are localhost / same-origin oriented

### UI gaps (API can still do these)

- Rename or delete a workspace, or edit its prompt and tool packs
- Snooze a reminder by `+1d`
- Pin a memory or save a global memory from the Memory form
- View daily markdown logs
- Change provider, temperature, predict length, tool caps, currency, or search flags from the Settings form

### Data and prompt

- Fit an unlimited thread into a 4096-token window; older history is dropped
- Inject an untrimmed PROFILE or workspace file when it exceeds the snippet budget
- Log health or finance for a past day from the tools or the log forms (tools and forms use today; some HTTP routes accept `day`)
- Give a new UI workspace any pack other than `core_memory` without an API PATCH
- Delete the last workspace

### Math and dates

- Evaluate anything except bounded arithmetic in `/calc` or `calculate`
- Parse free-form reminder times outside the documented formats

## Static

- The limits above are properties of the current source
- Defaults that protect 4 GB VRAM: `NUM_CTX=4096`, `NUM_PREDICT=512`, `TEMPERATURE=0.3`, `KEEP_ALIVE=30m`, at most 6 tool schemas, thinking capped at 768 extra tokens (and can be turned off), semantic search off

## Dynamic

- Whether a limit bites on a given turn depends on `NUM_CTX`, workspace packs, installed models, and VRAM
- SQLite and markdown contents grow as you use the app; they do not change these product limits

## Related

- [docs index](README.md)
- [HTTP API](api.md)
- [Configuration](configuration.md)
- [Tools](tools.md)
- [Chat](chat.md)
