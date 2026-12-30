# Configuration

## What it is

Hearth reads `.env` at startup (`python-dotenv`). A subset of keys can be overridden in the SQLite `settings` table. Overrides win over `.env` for those keys. `OPENAI_COMPAT_API_KEY` is never stored in SQLite.

`setup.ps1` copies `.env.example` to `.env` only when `.env` is missing.

## How to use it

1. Edit `.env` in the project root
2. Restart the server so process-level keys (`HOST`, `PORT`, `DATA_DIR`, provider URLs) reload
3. Or use Settings for the keys the form exposes; those take effect without a restart

To upgrade the brain later, edit `.env` only. No application code change is required.

### Larger local model

```env
OLLAMA_MODEL=your-new-tag
NUM_CTX=8192
```

Raise `NUM_CTX` only if the GPU pill still shows 100% offload.

### OpenAI-compatible server

```env
LLM_PROVIDER=openai_compat
OPENAI_COMPAT_BASE_URL=http://127.0.0.1:8001
OPENAI_COMPAT_API_KEY=
OPENAI_COMPAT_MODEL=your-model
```

You can also set `llm_provider` through `POST /api/settings`. The OpenAI-compat URL, key, and model remain `.env`-only.

## Keys

| Key | Default | Settings form | `POST /api/settings` | Notes |
|-----|---------|---------------|----------------------|--------|
| `LLM_PROVIDER` | `ollama` | No | Yes | `ollama` or `openai_compat` |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Yes | Yes | Must be http(s) when posted |
| `OLLAMA_MODEL` | empty | Yes | Yes | Required for Ollama chat |
| `OLLAMA_DISABLE_THINK` | `false` | Yes | Yes | `true` sends `think: false` when supported |
| `KEEP_ALIVE` | `30m` | No | No | Ollama keep-alive |
| `NUM_CTX` | `4096` | Yes | Yes | `.env` sets the starting size for each model. Minimum 512; maximum is the model's own limit (131072 when unknown). UI choices are saved per model |
| `NUM_PREDICT` | `512` | No | No | Minimum 32; up to 768 more while Ollama thinking is active |
| `TEMPERATURE` | `0.3` | No | No | |
| `MAX_TOOLS_PER_TURN` | `6` | No | No | Clamped to 1–6 |
| `MAX_TOOL_STEPS` | `4` | No | No | Clamped to 1–8 |
| `AUTO_SWITCH_WORKSPACE` | `false` | Yes | Yes | |
| `ENABLE_WEB_SEARCH` | `true` | Yes | Yes | Enables `/search` and the `web_search` tool |
| `KEENABLE_API_KEY` | empty | No | No | Optional web search key. Never written to SQLite |
| `TAVILY_API_KEY` | empty | No | No | Optional web search key. Never written to SQLite |
| `SEMANTIC_SEARCH_ENABLED` | `false` | No | No | Stub still returns no hits |
| `OPENAI_COMPAT_BASE_URL` | empty | No | No | Required for openai_compat |
| `OPENAI_COMPAT_API_KEY` | empty | No | No | Never written to SQLite |
| `OPENAI_COMPAT_MODEL` | empty | No | No | Required for openai_compat |
| `DEFAULT_CURRENCY` | `INR` | No | No | Finance default |
| `HOST` | `127.0.0.1` | No | No | `run.ps1` ignores this and binds localhost |
| `PORT` | `8000` | No | No | `run.ps1` ignores this and uses 8000 |
| `SHOW_THINKING` | `true` | Yes | Yes | Shows the Thinking panel in chat |
| `DATA_DIR` | `<project>/data` | No | No | Env only; used by smoke tests |

`GET /api/settings` also returns `semantic_search_enabled` and `default_currency` for display. The shipped POST body cannot change those two.

Keys in `OVERRIDE_KEYS` would apply if they were present in the SQLite `settings` table. The HTTP API only writes the POST fields listed above.

## Static

- Defaults in `app/config.py` and `.env.example`
- Clamp rules for `NUM_CTX`, `NUM_PREDICT`, tool caps
- Generation reserve 700 and thinking allowance 768 (code constants, not env keys)
- Override allowlist in `OVERRIDE_KEYS`

## Dynamic

- `.env` contents
- SQLite overrides after Settings or `POST /api/settings`
- Live provider reachability (not a config key)

## What you can do

- Keep 4 GB-friendly defaults
- Override model, URL, context, and thinking flags from the UI
- Switch provider in `.env` or through the settings API
- Point `DATA_DIR` at another folder for isolated runs

## What you cannot do

- Persist the OpenAI-compat API key through Settings
- Turn on real semantic search by flipping the flag; it is a stub
- Rely on `HOST`/`PORT` in `.env` when starting with `run.ps1`
- Set `MAX_TOOLS_PER_TURN` above 6 or `MAX_TOOL_STEPS` above 8; values are clamped
- Change the 700-token generation reserve without editing code

## Related

- [Settings](settings.md)
- [Getting started](getting-started.md)
- [Status and GPU](status-and-gpu.md)
- [Tools](tools.md)
- [Limits](limits.md)
