# Status and GPU

## What it is

The top bar reports the active model, GPU offload, and last-turn context size. The same facts are available from `/status` and `GET /api/system/status`. The UI polls status every 15 seconds.

Hearth is built to keep the chat model on the GPU. Partial CPU offload is shown as a warning. The app does not silently switch the model to CPU.

## How to use it

### Model pill

- `Model unset` when no tag is configured
- Otherwise the configured tag
- Green dot when a model is configured and the provider is reachable; amber otherwise
- Click the pill to open Settings

### GPU pill

| Label | Meaning |
|-------|---------|
| `Ollama offline` | Provider health check failed |
| `Model idle` | Provider reachable, no model loaded in Ollama `/api/ps` |
| `GPU unknown` | A model is loaded but offload percent could not be computed |
| `{n}% GPU · {gb} GB` | `size_vram / size` from Ollama, VRAM in GB |
| `… · CPU offload` | Offload percent is below 99 |

Partial offload turns the GPU dot red.

### Load or unload the model by hand

Click the GPU pill to control whether the model sits in memory:

- When the pill reads `Model idle`, a click loads the configured model ahead of time, so your next message starts faster. The pill shows `Loading model…` until it is ready.
- When a model is loaded, a click unloads it right away and frees its memory. The pill shows `Unloading model…` until Ollama has released it.
- When the pill reads `Ollama offline`, a click checks the connection again. With no model chosen, a click opens Settings.

Hover over the pill to see which model a click affects. If the loaded model differs from the one chosen in Settings, the first click unloads the old model and the next click loads the new one.

Preloading uses the same context size as chat and generates no text. Automatic behavior stays the same: sending a message loads the model if needed, and Ollama still unloads it after `KEEP_ALIVE`. The control is unavailable while a reply is in progress.

### Context pill

`{estimate} / {NUM_CTX} tok`: the estimate for the last model turn and the context size in use for the active model. Click the pill to change that size within the model's range (see [Settings](settings.md#context-size)). Hover to see the model's maximum. See also [Context Inspector](context-inspector.md).

### `/status`

Send `/status` in chat. The reply includes provider, model, reachable flag, GPU line, `NUM_CTX`, and installed tags. This queries the provider; it does not run a chat completion.

### Confirm 100% GPU

1. Load the model (click the GPU pill, chat once, or `ollama run <tag>`)
2. Read the GPU pill. If you loaded the model outside Hearth, wait for the next status poll or send `/status`
3. If you see CPU offload, lower `NUM_CTX`, pick a smaller model, or free VRAM

### OpenAI-compat provider

When `LLM_PROVIDER=openai_compat`, GPU percent, VRAM, and size are null. `loaded` means the server answered health. The GPU pill then shows `GPU unknown` or `Model idle` rather than an offload percent, and clicking it does nothing.

## Static

- Poll interval: 15 seconds
- Partial-CPU threshold: GPU percent below 99
- Pill titles: `Active model`, `GPU offload`, `Estimated context for the last turn`
- Default pill text: `Model unset`, `GPU —`, `0 / 4,096 tok`

## Dynamic

- Reachability, installed tags, loaded model
- GPU percent and VRAM
- Configured model and `NUM_CTX`
- Context estimate after a turn

## What you can do

- See at a glance whether Ollama is up and whether the model is fully on GPU
- Jump to Settings from the model pill
- Load or unload an Ollama model from the GPU pill
- Print the same status with `/status`
- Read the raw JSON from `GET /api/system/status` or `GET /api/health`

## What you cannot do

- Force 100% GPU from the UI; you can only change model or `NUM_CTX`
- Get GPU offload numbers from an OpenAI-compat server, or load and unload its model
- See a loaded-model reading until Ollama has the model in memory
- Treat `Model idle` as an error; it means nothing is loaded yet

## Related

- [Getting started](getting-started.md)
- [Settings](settings.md)
- [Configuration](configuration.md)
- [Slash commands](slash-commands.md)
- [Context Inspector](context-inspector.md)
