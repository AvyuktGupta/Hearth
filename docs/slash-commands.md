# Slash commands

## What it is

Slash commands are chat messages whose first non-space character is `/`. The server handles them in `app/slash_commands.py` with no model call and no GPU. `/search` is the exception and hands its results to the model. The command and the reply are still saved on the current thread.

The browser only autocompletes command names. Execution is always on the server.

## How to use it

Type the command in the Chat composer and send it. `/help` lists every command.

| Command | Usage | Result |
|---------|--------|--------|
| `/help` | `/help` | Lists all commands |
| `/search` | `/search <query>` | Searches the web and has the model answer from the results |
| `/switch` | `/switch <slug>` | Switches workspace and opens that workspace’s latest thread if one exists |
| `/new` | `/new [title]` | Starts a thread in the current workspace. Default title `New chat` |
| `/remember` | `/remember <text>` | Saves a workspace memory and a daily log line |
| `/idea` | `/idea <text>` | Adds an inbox idea. Title is the first line, max 200 characters |
| `/remind` | `/remind <when> \| <title>` | Creates a one-shot reminder |
| `/note` | `/note <text>` | Appends a timestamped bullet to the workspace markdown file |
| `/calc` | `/calc <expr>` | Evaluates arithmetic with the same safe evaluator as the `calculate` tool |
| `/tools` | `/tools` | Lists tools selected for this workspace, with the per-turn cap |
| `/status` | `/status` | Provider, model, reachability, GPU line, `NUM_CTX`, installed tags |

Unknown commands reply `Unknown command \`/...\`. Try \`/help\`.` and set `ok: false`.

### `/search`

Queries can be up to 400 characters. `/web` and `/google` are aliases. If the model is unavailable, the reply lists the results without a summary. See [Web search](web-search.md).

### `/remind` time formats

Preferred form: `/remind tomorrow 09:00 | Call the bank`

If you omit `|`, the parser tries the first 3, then 2, then 1 tokens as the time, and treats the rest as the title.

Accepted `when` values:

- `+Nm`, `+Nh`, `+Nd` — for example `+30m`, `+2h`, `+3d`
- `YYYY-MM-DD` or `YYYY-MM-DD HH:MM` — date alone defaults to 09:00
- `today` or `today HH:MM` — time omitted defaults to 09:00
- `tomorrow` or `tomorrow HH:MM` — time omitted defaults to 09:00
- `HH:MM` — today, or tomorrow if that time has already passed

Parse failures reply with: `use YYYY-MM-DD HH:MM, today HH:MM, tomorrow HH:MM, +30m, +2h, or +3d`

Slash `/remind` always stores `recurrence` as `none`. Use the Reminders view or the `create_reminder` tool for daily, weekly, or monthly.

### `/calc` limits

Same rules as [Tools](tools.md) math:

- Expression length 1–200
- Operators: `+ - * / // % **` and unary `+` `-`
- `mod` is rewritten to `%`
- Integer exponents only, absolute exponent at most 12
- At most 40 AST nodes
- Absolute result at most `1e18`
- No names, calls, lists, or comparisons

### `/switch`

The slug must match `^[a-z0-9_-]{1,40}$` and must already exist. The reply lists known slugs when the name is unknown.

### `/status`

This command does talk to Ollama (or the OpenAI-compat server) for health and GPU process status. It still does not call the chat model.

## Static

- The 11-command list and descriptions
- Autocomplete hints in `static/app.js`
- Reminder parse patterns
- Math limits
- `/remember` stores empty tags and `pinned=0`
- `/remind` recurrence is always `none`

## Dynamic

- Saved memories, ideas, reminders, and notes
- Active workspace and thread after `/switch` or `/new`
- Live `/status` fields
- `/tools` output, which follows the workspace packs and current cap

## What you can do

- Run every command with Ollama stopped; `/status` will report the provider as unreachable and `/search` will list results without a summary
- Create reminders, memories, ideas, and notes without waiting for the model
- Check which tools the current workspace can offer
- Switch workspace from the composer

## What you cannot do

- Make a slash command other than `/search` call the language model
- Set reminder recurrence with `/remind`
- Pin a memory or add tags with `/remember` (use the memory API or the `save_memory` tool)
- Run a command from the autocomplete menu without sending the message
- Use `/calc` as a full programming language
- Rely on `/tools` to show tools trimmed by the schema cap as a separate “hidden but executable” list; it lists the selected set only. Execution can still run other tools from the same packs if the model names them

## Related

- [Chat](chat.md)
- [Reminders](reminders.md)
- [Memory](memory.md)
- [Ideas and notes](ideas-and-notes.md)
- [Tools](tools.md)
- [Status and GPU](status-and-gpu.md)
