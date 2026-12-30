# Getting started

## What it is

Getting started covers installing Hearth, starting the local server, picking an already-installed Ollama model, confirming GPU offload, and running the offline smoke tests.

## How to use it

### Requirements

- Windows 10/11 for the PowerShell scripts (Linux and macOS can run uvicorn by hand)
- Python 3.10 or newer
- [Ollama](https://ollama.com) running locally, with at least one model already installed
- A GPU that can keep that model at 100% offload (the defaults assume 4 GB VRAM)

### Windows setup

From the project root:

```powershell
.\setup.ps1
```

`setup.ps1`:

1. Finds Python 3.10+
2. Creates `.venv` if needed
3. Installs packages from `requirements.txt`
4. Copies `.env.example` to `.env` only when `.env` is missing
5. Creates `data/memory/workspaces/` and `data/memory/daily/`
6. Asks Ollama at `http://localhost:11434/api/tags` for installed tags and prints them

The script never runs `ollama pull`. If Ollama is down or has no models, setup still finishes and warns you.

### Windows run

```powershell
.\run.ps1
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000). `run.ps1` always binds `127.0.0.1:8000`. It requires `.venv` from setup.

### Linux or macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Pick a model

If `OLLAMA_MODEL` is empty, the setup banner appears:

- Ollama reachable, tags installed, model unset: pick a tag and click **Save model**
- Ollama reachable, no tags: the banner tells you to pull a model yourself
- Ollama unreachable: start Ollama, then pick a tag

You can also set the tag in **Settings** → **Installed model tag** → **Save settings**, or put `OLLAMA_MODEL=<tag>` in `.env` before start. A Settings save writes a SQLite override that wins over `.env` for that key. See [Configuration](configuration.md).

### Confirm 100% GPU execution

1. Start Ollama and load the model (click the GPU pill in the top bar, send any chat message, or run `ollama run <tag>` once).
2. Look at the GPU pill. A healthy reading looks like `100% GPU · 2.1 GB`.
3. If the pill adds `CPU offload`, lower `NUM_CTX`, pick a smaller model, or free VRAM.

You can also send `/status` in chat. Details: [Status and GPU](status-and-gpu.md).

### Offline smoke tests

These tests do not need Ollama:

```powershell
.\.venv\Scripts\python.exe scripts\smoke_test.py
```

They use a temporary `DATA_DIR` and point Ollama at an unused port.

## Static

- Setup never downloads a model
- `run.ps1` host and port are hardcoded to `127.0.0.1` and `8000`
- Default `.env.example` values: `NUM_CTX=4096`, `NUM_PREDICT=512`, `TEMPERATURE=0.3`, `KEEP_ALIVE=30m`, `OLLAMA_DISABLE_THINK=false`, `SHOW_THINKING=true`, web search on, semantic search off
- Python packages: FastAPI, uvicorn, httpx, Pydantic, python-dotenv, pytest
- `winotify` is not in `requirements.txt`

## Dynamic

- Installed Ollama tags (read live from Ollama)
- Chosen model tag (`.env` or Settings override)
- GPU percent and VRAM after the model is loaded
- Contents of `.env` after you edit it
- Runtime data under `data/` once the app has started

## What you can do

- Install and start the app offline after Ollama and a model are already on the machine
- Choose any installed Ollama tag from the banner or Settings
- Run smoke tests with Ollama stopped
- Later switch to a larger local model or an OpenAI-compatible server by editing `.env` ([Configuration](configuration.md))

## What you cannot do

- Have setup or the app pull a model for you
- Use the UI until the backend is running
- Chat with the model until a tag is selected and the provider is reachable
- Rely on `HOST` / `PORT` in `.env` when you start with `run.ps1` — that script ignores those two keys and always uses `127.0.0.1:8000`
- Get native Windows toast reminders unless you install `winotify` yourself; browser notifications still work

## Related

- [UI overview](ui-overview.md)
- [Settings](settings.md)
- [Status and GPU](status-and-gpu.md)
- [Configuration](configuration.md)
- [Limits](limits.md)
