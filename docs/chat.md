# Chat

## What it is

Chat is the only path that calls the language model. You type in the composer, the server builds a token-budgeted prompt, the model may call tools, and the reply streams back into the thread. Slash commands also go through the composer, but they skip the model. See [Slash commands](slash-commands.md).

## How to use it

1. Open **Chat**.
2. Pick a workspace and a thread (or send a message to create a thread).
3. Type a message and press **Enter** or **Send**.
4. Watch the streamed reply. If tools ran, expand **Tools Used · …** on the assistant bubble.
5. Click **Stop** to abort the stream. The live bubble shows `Stopped.`
6. Open **Inspector** to see what the model was given on that turn.

The UI always posts to `POST /api/chat/stream`. If the stream fails before the first `meta` event, it falls back to `POST /api/chat`.

### What the model sees

On each normal (non-slash) turn the server builds:

1. System rules, including local time, workspace name, and the workspace system prompt
2. Trimmed `PROFILE.md`
3. Trimmed workspace markdown
4. Up to five FTS memory hits for your message
5. Pending or snoozed reminders due by the end of today (at most five)
6. Recent thread history that still fits the token budget
7. Tool schemas for this workspace (at most `MAX_TOOLS_PER_TURN`, default 6)

Token counts are approximate: `max(1, len(text) // 4)`. A reserve of 700 tokens is held back for the reply. If the estimate still exceeds `NUM_CTX - 700`, oldest history groups are dropped.

### Tool loop

The model may call tools for up to `MAX_TOOL_STEPS` rounds (default 4, clamp 1–8). After that the server asks for a final text reply with tools turned off. Tool result text stored on the thread is truncated to 4000 characters.

System rules tell the model to call tools for math, dates, logs, memories, and reminders, to treat tool output as ground truth, and never to invent numeric totals.

### Suggestion banner

If your message matches another workspace’s keywords more strongly than the current one, a banner appears: `Looks like {name} — Switch workspace?` with **Switch workspace** and **Dismiss**. Slash messages skip this. Reminder-only phrasing stays in the current workspace when that workspace has the `scheduler` pack. If **Auto-switch workspace on topic shift** is on, the server switches before the model runs. See [Workspaces](workspaces.md).

### Markdown in replies

Assistant text is rendered as markdown: headings, bold, italic, lists, tables, inline code, and fenced code with a **Copy** button. User messages stay plain text.

### When the model is missing or down

- No model selected: the assistant reply tells you to open Settings and pick an installed tag
- Provider unreachable or chat error: the error text is saved as the assistant reply

## Static

- System rules in `build_system_core()` in `app/context_builder.py`
- Generation reserve: 700 tokens
- Token estimate: characters divided by 4
- Context budgets at `NUM_CTX=4096`: system 350, profile 120, workspace notes 200, memories 350, reminders 100 (each scales with `NUM_CTX`)
- Chat message length: 1–8000 characters
- Stream fallback chunk size for non-stream replies: 24 characters
- Empty-state copy: `Start a local conversation`

## Dynamic

- Workspace system prompt and tool packs
- Profile, workspace notes, memories, today’s reminders
- Thread history
- Model tag, `NUM_CTX`, thinking flags
- Last-turn inspector payload (`LAST_CONTEXT` in the server process; cleared on restart)
- Suggestion banner contents

## What you can do

- Hold a multi-turn conversation in the active thread
- Let the model call tools that belong to the workspace packs
- Stop a stream
- Use slash commands in the same composer without loading the GPU
- Inspect the prompt budget after a turn

## What you cannot do

- Trigger the model from reminders, Settings, or CRUD forms
- Get a model reply from a slash command
- Keep the full thread in the prompt when it no longer fits `NUM_CTX`
- Rely on background summarization of old messages (there is none)
- Send more than 8000 characters in one message
- See raw `tool` role rows in the chat list; they are folded into the assistant **Tools Used** block
- Expect OpenAI-compat streaming to emit tokens one by one; that provider returns the final reply as a single chunk

## Related

- [Slash commands](slash-commands.md)
- [Tools](tools.md)
- [Context Inspector](context-inspector.md)
- [Workspaces](workspaces.md)
- [Threads](threads.md)
