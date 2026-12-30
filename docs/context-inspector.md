# Context Inspector

## What it is

The Context Inspector shows the token budget and injected extras for the last chat turn that built a prompt. Slash commands other than `/search` do not rebuild context, so a slash reply leaves the previous inspector payload in place.

The empty hint is: `Send a message to see the exact prompt budget for the last turn.`

## How to use it

1. Send a normal chat message (or `/search`)
2. Click **Inspector** in the top bar
3. Read the definition list
4. Close with **✕**

The context pill in the top bar shows `total_est_tok` from the same payload against the context size currently in use. The inspector's `NUM_CTX` row keeps the size used on that turn.

On page load the UI also fetches `GET /api/context/last`. That object lives in the server process. Restarting the server empties it until the next model turn.

### Fields

| Label | Meaning |
|-------|---------|
| **System** | Tokens in the core system rules and workspace prompt |
| **Profile** | Tokens in the trimmed PROFILE.md snippet |
| **Workspace notes** | Tokens in the trimmed workspace markdown snippet |
| **Memories** | Tokens in injected FTS hits |
| **Reminders** | Tokens in the upcoming-reminders snippet |
| **History** | Tokens in the selected thread messages |
| **Tools** | Tokens in the tool schema JSON |
| **Total estimate** | System text + history + tools |
| **NUM_CTX** | Configured context window |
| **Injected memories** | Id, workspace, and content of memories placed in the prompt |
| **Active tools** | Tool names selected for this turn |

Counts are estimates (`characters / 4`), not the model’s tokenizer.

Budgets at 4096 context, scaled when `NUM_CTX` changes:

- System 350, profile 120, workspace 200, memories 350, reminders 100
- Generation reserve 700. While Ollama thinking is active it grows to `NUM_PREDICT` + the thinking allowance + 100, up to half of `NUM_CTX`
- History gets whatever remains, with a floor of 64
- Hard cap: never exceed `NUM_CTX` minus the reserve; oldest history is dropped first

## Static

- Inspector labels and empty hint
- Budget bases and the 700-token reserve
- Token estimate formula
- Upcoming reminders: pending or snoozed, due by end of today, at most 5

## Dynamic

- Every number and list after a model turn
- `NUM_CTX` from Settings or `.env`
- Which memories and tools were injected
- Whether `LAST_CONTEXT` is empty after a restart

## What you can do

- See why a turn was short on history
- Confirm which memories the model actually received
- Confirm which tools were offered
- Compare the total estimate with `NUM_CTX`

## What you cannot do

- Inspect a turn that has not happened yet
- See the full raw prompt text in the Inspector (it shows counts and injected memory/tool lists)
- Treat the estimate as an exact tokenizer count
- Expect slash commands other than `/search` to refresh the inspector
- Keep the last payload across a server restart

## Related

- [Chat](chat.md)
- [Memory](memory.md)
- [Tools](tools.md)
- [Status and GPU](status-and-gpu.md)
