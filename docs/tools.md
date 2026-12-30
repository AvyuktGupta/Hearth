# Tools

## What it is

Tools are Python functions the model can call during a chat turn. They write and read SQLite, parse dates, and compute totals. The model is instructed to treat tool output as ground truth. Slash commands and the CRUD views do the same jobs without going through the model.

Every tool call is written to the tool audit log (Settings → **Tool audit log**).

## How to use it

You do not invoke tools by name in the UI. You:

1. Chat in a workspace whose packs include the tool
2. Ask in plain language, for example “remind me tomorrow at 9 to call the bank” or “what did I spend this month?”
3. Expand **Tools Used** on the reply to see names, arguments, and results

`/tools` lists the tools currently selected for the active workspace.

If a workspace lacks a pack, the model cannot use those tools. Philosophy and new UI workspaces start with `core_memory` only. Patch `tool_packs` through the API to add packs. See [Workspaces](workspaces.md) and [HTTP API](api.md).

### Packs and tools

| Pack | Tools |
|------|--------|
| `core_memory` | `save_memory`, `search_memory`, `save_idea`, `list_pinned_memories`, `list_ideas` |
| `scheduler` | `create_reminder`, `list_reminders`, `complete_reminder`, `snooze_reminder` |
| `math` | `calculate` |
| `health` | `add_health_entry`, `get_health_summary`, `list_health_entries` |
| `finance` | `add_finance_entry`, `get_finance_summary`, `list_finance_entries` |
| `web` | `web_search` |

### Schema cap

`MAX_TOOLS_PER_TURN` defaults to 6 and is clamped to 1–6. Selection:

1. One tool from each attached pack, in pack order
2. Fill remaining slots in pack order
3. Sort the chosen set by pack, priority, and name

If `ENABLE_WEB_SEARCH=true` (the default), the `web` pack is put first in every workspace, even when the workspace did not list it. If the flag is false, `web` is stripped.

A tool that belongs to a workspace pack can still run if the model names it, even when it was trimmed from the schema list.

### Tool details

**`save_memory`** — `content` 1–2000, `tags` up to 200, `pinned`, `global_memory`. Writes SQLite and a daily log line. Semantic index call is a no-op.

**`search_memory`** — `query` 1–300, `limit` 1–10. Returns FTS `hits` and `semantic_hits` (always empty in this build).

**`save_idea`** — `title` 1–200, `details` up to 2000, optional `target_date`. Status starts as `inbox`.

**`list_pinned_memories`** — `limit` 1–20. Workspace pins plus global pins.

**`list_ideas`** — `status` inbox/active/archived/all, `limit` 1–30. Current workspace only.

**`create_reminder`** — `title` 1–200, `when` up to 64, `notes` up to 1000, `recurrence` none/daily/weekly/monthly. `when` uses the same parser as `/remind`.

**`list_reminders`** — `status` pending/fired/snoozed/done/all, `limit` 1–30. The list is global, not filtered by workspace.

**`complete_reminder`** — `reminder_id` ≥ 1. Sets status `done`.

**`snooze_reminder`** — `reminder_id`, `duration` `+15m` / `+1h` / `+1d`. Ends as `pending` with a new `due_at`.

**`calculate`** — `expression` 1–200. See math limits below.

**`add_health_entry`** — category meal/drink/activity/sleep/metric/note, `label` 1–120, qty/kcal/protein/duration ≥ 0, `unit` up to 24. Always logs **today**.

**`get_health_summary`** — optional `day` `YYYY-MM-DD`. Python Decimal totals.

**`list_health_entries`** — optional `day`, `limit` 1–50.

**`add_finance_entry`** — kind income/expense/saving/planned, `amount` > 0, category up to 80, note up to 300, optional `currency`. Always logs **today**. Amounts quantized to 2 decimals.

**`get_finance_summary`** — `period` day/month/all.

**`list_finance_entries`** — `period`, `limit` 1–50.

**`web_search`** — `query` 1–400. Returns numbered results with title, URL, date, and an excerpt. At most 2 searches per turn; after a search, other tools are paused until the next message. See [Web search](web-search.md).

### Math limits (`calculate` and `/calc`)

- `+ - * / // % **`, unary plus and minus
- `mod` rewritten to `%`
- Integer exponents, absolute value at most 12
- At most 40 AST nodes
- Absolute result at most `1e18`
- No variables, function calls, lists, or comparisons

### Validation

Bad arguments return `status: validation_error` with a `fix` string. The system prompt tells the model to retry once. Unknown tools and tools outside the workspace packs return `status: error`.

## Static

- The registry, pack names, priorities, and argument schemas
- Seeded workspace → pack mapping
- Default cap of 6 schemas and 4 tool steps
- Web search providers and limits
- Semantic search stub (`semantic_hits` is always `[]`)

## Dynamic

- Which packs a workspace has after create or PATCH
- `MAX_TOOLS_PER_TURN`, `MAX_TOOL_STEPS`, `ENABLE_WEB_SEARCH` from config
- Audit log rows
- Data the tools write (memories, reminders, logs)

## What you can do

- Let the model log, search, calculate, and remind through tools
- See every call in the audit log
- Raise or lower the schema cap in `.env` (still clamped to 6)
- Let the model search the web, or turn that off in Settings

## What you cannot do

- Call tools from a slash command other than `/search` and `/calc` (which uses the math evaluator directly)
- Get semantic hits in this build
- Log a health or finance row for a past day through the tools (tools always use today; the health/finance HTTP APIs accept an optional `day`)
- Filter `list_reminders` by workspace
- Exceed 6 tool schemas per turn
- Expect Philosophy or a new UI workspace to create reminders or do math until packs are added

## Related

- [Chat](chat.md)
- [Slash commands](slash-commands.md)
- [Reminders](reminders.md)
- [Memory](memory.md)
- [Health log](health.md)
- [Finance log](finance.md)
- [Settings](settings.md)
