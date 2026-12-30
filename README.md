# Hearth — Local GPU-Only Personal Assistant

Hearth is a standalone local chat assistant for a Windows PC with a 4 GB VRAM GPU dedicated to Ollama and 16 GB of system RAM. The language model runs only in Ollama (or a later OpenAI-compatible server). Python handles storage, math, dates, reminders, and the UI. The app stays usable offline and starts from a blank profile.

## What it does

- Multi-topic workspaces: General, Health, Philosophy, Plans & Ideas, Finance, plus workspaces you create
- Token-budgeted context so a 4096-token window does not silently overflow
- Deterministic tools for memory, reminders, math, health logs, and finance totals
- Web search, either with `/search <query>` or whenever the model needs information it lacks. No API key required
- Slash commands (`/help`, `/remind`, `/calc`, `/switch`, …) that, apart from `/search`, never call the model
- Local reminders with in-browser alerts and optional Windows toasts
- A Context Inspector that shows exactly what the model saw on the last turn
- A Thinking panel above each reply that shows the model's reasoning and any other output left out of the final answer

The LLM generates text only when you send a chat message, and you can preload or unload it by clicking the GPU pill. There is no background summarization, no automatic `ollama pull`, and no CPU embedding or voice stack.

## Requirements

- Windows 10/11
- Python 3.10 or newer
- [Ollama](https://ollama.com) running locally with at least one model already installed
- A GPU that can keep that model at 100% offload (4 GB VRAM default)

## Setup

```powershell
.\setup.ps1
```

`setup.ps1` creates `.venv`, installs the lightweight Python packages, copies `.env.example` to `.env` if needed, creates `data/memory/`, and prints installed Ollama tags. It never downloads a model.

If `OLLAMA_MODEL` is empty, open the app and pick an installed tag in the setup banner or Settings.

## Run

```powershell
.\run.ps1
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000). The server binds to localhost only.

On Linux or macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Confirm 100% GPU execution

1. Start Ollama and load your model (click the GPU pill in the top bar, send any chat message, or run `ollama run <tag>` once).
2. Look at the top status bar. The GPU pill should read like `100% GPU · 2.1 GB`.
3. If the pill warns about CPU offload, lower `NUM_CTX`, pick a smaller model, or free VRAM. Partial CPU offload is a warning, not a silent fallback.

You can also run `/status` in chat. Clicking the GPU pill again unloads the model and frees its memory.

## Upgrade the brain later

Edit `.env` only:

- Larger local Ollama model: set `OLLAMA_MODEL` to the new tag and raise `NUM_CTX` if VRAM allows
- OpenAI-compatible server (`vLLM`, `llama.cpp`, remote API):

```env
LLM_PROVIDER=openai_compat
OPENAI_COMPAT_BASE_URL=http://127.0.0.1:8001
OPENAI_COMPAT_API_KEY=
OPENAI_COMPAT_MODEL=your-model
```

No application code rewrite is required.

## Offline smoke tests

These tests do not need Ollama or an internet connection:

```powershell
.\.venv\Scripts\python.exe scripts\smoke_test.py
```

## Data

Runtime state lives in `data/` (git-ignored):

- `data/assistant.db` — SQLite
- `data/memory/PROFILE.md` — blank profile template
- `data/memory/workspaces/<slug>.md`
- `data/memory/daily/YYYY-MM-DD.md`

## Defaults that protect 4 GB VRAM

- `NUM_CTX=4096`, `NUM_PREDICT=512`, `TEMPERATURE=0.3`, `KEEP_ALIVE=30m`
- At most 6 tool schemas per turn
- Model thinking is on and adds up to 768 generation tokens. Set `OLLAMA_DISABLE_THINK=true` or turn it off in Settings for faster replies
- Web search results are sized to fit `NUM_CTX`. Turn search off in Settings to keep everything offline
- Semantic search stays off until you opt in after a hardware upgrade

## Documentation

How-to pages for every feature — UI, slash commands, tools, data files, API, and limits — live in [docs/README.md](docs/README.md).
