# Settings

## What it is

The Settings view saves a small set of runtime overrides into SQLite. The page copy says: `Runtime overrides are stored locally. Secrets stay in .env.` “Locally” means the `settings` table in `data/assistant.db`, not the browser.

The same view shows a read-only **Tool audit log**.

## How to use it

Open **Settings**, or click the model pill in the top bar.

Fields the form actually saves:

| Field | Maps to | Notes |
|-------|---------|--------|
| **Ollama URL** | `OLLAMA_BASE_URL` | Must start with `http://` or `https://` |
| **Installed model tag** | `OLLAMA_MODEL` | Options come from the live installed-tag list |
| **Context size (tokens)** | `NUM_CTX` for the selected model | Any whole number from 512 to the model's maximum |
| **Allow web search** | `ENABLE_WEB_SEARCH` | Default on. See [Web search](web-search.md) |
| **Auto-switch workspace on topic shift** | `AUTO_SWITCH_WORKSPACE` | Default off |
| **Let the model think before replying (slower)** | `OLLAMA_DISABLE_THINK` | Default on (`OLLAMA_DISABLE_THINK=false`); turning it off sends `think: false` |
| **Show the model's thinking and other hidden output** | `SHOW_THINKING` | Default on; turning it off hides the Thinking panel but keeps saving the output |

Click **Save settings**. A toast says `Settings saved`. Status pills refresh.

If the installed-tag list is empty, the model `<select>` shows `Select an installed tag` and you cannot pick a new tag until Ollama returns models.

### Context size

The range follows the model picked in **Installed model tag**, before you save. Drag the slider, type an exact value, click **Min** or **Max**, or choose a preset. The same control opens when you click the context pill in the top bar.

Hearth reads the maximum from Ollama. Models do not publish a minimum, so the floor is 512. Each model remembers its own size. A model you have not adjusted starts at the `.env` value of `NUM_CTX` (4096 by default), lowered to the model's maximum when needed. If the server does not report a maximum, the range stops at 131072.

### Tool audit log

Heading: `Tool audit log`. Subcopy: `Read-only trace of deterministic tool calls.` Empty copy: `No tool calls recorded yet.`

The UI loads `GET /api/audit-logs` (default 50 rows, API allows 1–200). Each row is a tool name, workspace, success flag, and latency from chat-time tool execution.

### Setup banner vs Settings

The setup banner only saves `ollama_model`. Use Settings for URL, context size, and the checkboxes.

## Static

- Form labels and checkbox copy
- POST validation: `num_ctx` from 512 to the model's maximum (131072 when unknown), Ollama URL must be http(s)
- Secrets such as `OPENAI_COMPAT_API_KEY` are never written to SQLite
- Audit log is append-only from the app’s point of view; the UI cannot clear it

## Dynamic

- Saved override values
- Installed model list
- Audit rows after chat tool calls

## What you can do

- Point Hearth at a different local Ollama URL
- Switch among installed tags without editing `.env`
- Raise `NUM_CTX` if VRAM allows
- Turn auto-switch, model thinking, and thinking display on or off
- Inspect recent tool calls

## What you cannot do

- Change `LLM_PROVIDER`, `NUM_PREDICT`, `TEMPERATURE`, `KEEP_ALIVE`, `MAX_TOOLS_PER_TURN`, `MAX_TOOL_STEPS`, `SEMANTIC_SEARCH_ENABLED`, or `DEFAULT_CURRENCY` from this form
- Store an OpenAI-compat API key in Settings
- Download a model from Settings
- Edit `.env` from the UI
- Clear the audit log from the UI

`POST /api/settings` also accepts `llm_provider` (`ollama` or `openai_compat`). The form does not send that field. OpenAI-compat URL, key, and model stay in `.env`. See [Configuration](configuration.md).

## Related

- [Configuration](configuration.md)
- [Getting started](getting-started.md)
- [Status and GPU](status-and-gpu.md)
- [Tools](tools.md)
- [HTTP API](api.md)
