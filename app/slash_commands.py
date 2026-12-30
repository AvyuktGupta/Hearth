"""Deterministic slash commands. Zero GPU / LLM calls.

A valid `/search` is the one exception: app.main runs it as a chat turn.
"""

from __future__ import annotations

import json
from typing import Any

from app.config import get_settings
from app.db import get_db, list_workspaces, now_iso
from app.llm import get_provider
from app.memory.markdown_store import (
    PathTraversalError,
    append_daily,
    append_workspace_note,
    validate_slug,
)
from app.tools.math_tool import MathError, format_decimal, safe_eval
from app.tools.registry import list_tools_for_workspace
from app.tools.scheduler_tools import ReminderParseError, parse_when, to_iso
from app.web_search import MAX_QUERY

COMMANDS = [
    ("/help", "List slash commands"),
    ("/search <query>", "Search the web and answer from the results (uses the model)"),
    ("/switch <slug>", "Switch active workspace"),
    ("/new [title]", "Start a new thread in the current workspace"),
    ("/remember <text>", "Save text to current workspace memory"),
    ("/idea <text>", "Add an idea to the current workspace inbox"),
    ("/remind <when> | <title>", "Create a reminder with deterministic date parsing"),
    ("/note <text>", "Append a note to the active workspace markdown file"),
    ("/calc <expr>", "Evaluate a safe arithmetic expression"),
    ("/tools", "List tools active in the current workspace"),
    ("/status", "Show model, GPU offload, and context settings"),
]


SEARCH_COMMANDS = {"/search", "/web", "/google"}


def is_slash(message: str) -> bool:
    return (message or "").lstrip().startswith("/")


def search_query(message: str) -> str | None:
    """The query of a `/search` command that is ready to run, else None."""
    parts = (message or "").strip().split(maxsplit=1)
    if len(parts) < 2 or parts[0].lower() not in SEARCH_COMMANDS:
        return None
    query = " ".join(parts[1].split())
    if len(query) > MAX_QUERY or not get_settings().enable_web_search:
        return None
    return query


async def handle_slash(
    message: str,
    workspace_slug: str,
    thread_id: int | None,
) -> dict[str, Any]:
    text = message.strip()
    parts = text.split(maxsplit=1)
    cmd = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd == "/help":
        lines = ["Slash commands (only `/search` calls the model):"]
        lines.extend(f"- `{name}` — {desc}" for name, desc in COMMANDS)
        return _ok("\n".join(lines), workspace_slug, thread_id)

    if cmd in SEARCH_COMMANDS:
        if not get_settings().enable_web_search:
            reply = "Web search is turned off. You can turn it on in Settings."
        elif not arg:
            reply = "Usage: `/search <query>`, for example `/search latest Python release`"
        else:
            reply = f"That search is too long. Keep it under {MAX_QUERY} characters."
        return _ok(reply, workspace_slug, thread_id, ok=False)

    if cmd == "/switch":
        return _switch(arg, thread_id)

    if cmd == "/new":
        return _new_thread(workspace_slug, arg or "New chat")

    if cmd == "/remember":
        return _remember(workspace_slug, arg, thread_id)

    if cmd == "/idea":
        return _idea(workspace_slug, arg, thread_id)

    if cmd == "/remind":
        return _remind(workspace_slug, arg, thread_id)

    if cmd == "/note":
        return _note(workspace_slug, arg, thread_id)

    if cmd == "/calc":
        return _calc(arg, workspace_slug, thread_id)

    if cmd == "/tools":
        return _tools(workspace_slug, thread_id)

    if cmd == "/status":
        return await _status(workspace_slug, thread_id)

    return _ok(
        f"Unknown command `{cmd}`. Try `/help`.",
        workspace_slug,
        thread_id,
        ok=False,
    )


def _ok(
    reply: str,
    workspace_slug: str,
    thread_id: int | None,
    ok: bool = True,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = {
        "ok": ok,
        "slash": True,
        "reply": reply,
        "workspace_slug": workspace_slug,
        "thread_id": thread_id,
        "tool_trace": [],
        "suggestion": None,
        "context_debug": None,
    }
    if extra:
        payload.update(extra)
    return payload


def _switch(slug: str, thread_id: int | None) -> dict[str, Any]:
    try:
        validate_slug(slug)
    except PathTraversalError:
        return _ok("Invalid workspace slug.", slug or "", thread_id, ok=False)
    with get_db() as conn:
        row = conn.execute("SELECT slug, name FROM workspaces WHERE slug=?", (slug,)).fetchone()
        if not row:
            known = ", ".join(ws["slug"] for ws in list_workspaces(conn))
            return _ok(f"Unknown workspace `{slug}`. Known: {known}", slug, thread_id, ok=False)
        thread = conn.execute(
            """
            SELECT id FROM threads WHERE workspace_slug=?
            ORDER BY updated_at DESC LIMIT 1
            """,
            (slug,),
        ).fetchone()
    return _ok(
        f"Switched to **{row['name']}**.",
        slug,
        int(thread["id"]) if thread else None,
        extra={"switched": True},
    )


def _new_thread(workspace_slug: str, title: str) -> dict[str, Any]:
    created = now_iso()
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO threads(workspace_slug, title, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (workspace_slug, title[:120], created, created),
        )
        thread_id = int(cur.lastrowid)
    return _ok(f"Started new chat: **{title[:120]}**.", workspace_slug, thread_id, extra={"new_thread": True})


def _remember(workspace_slug: str, text: str, thread_id: int | None) -> dict[str, Any]:
    if not text:
        return _ok("Usage: `/remember <text>`", workspace_slug, thread_id, ok=False)
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO memories(workspace_slug, content, tags, pinned, created_at)
            VALUES (?, ?, '', 0, ?)
            """,
            (workspace_slug, text, now_iso()),
        )
        memory_id = int(cur.lastrowid)
    append_daily("memory", workspace_slug, text)
    return _ok(f"Saved memory #{memory_id}.", workspace_slug, thread_id)


def _idea(workspace_slug: str, text: str, thread_id: int | None) -> dict[str, Any]:
    if not text:
        return _ok("Usage: `/idea <text>`", workspace_slug, thread_id, ok=False)
    title = text.split("\n", 1)[0][:200]
    details = text if text != title else ""
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO ideas(workspace_slug, title, details, status, created_at)
            VALUES (?, ?, ?, 'inbox', ?)
            """,
            (workspace_slug, title, details, now_iso()),
        )
        idea_id = int(cur.lastrowid)
    append_daily("idea", workspace_slug, title)
    return _ok(f"Added idea #{idea_id} to the inbox.", workspace_slug, thread_id)


def _parse_remind_arg(arg: str) -> tuple[str, str]:
    if "|" in arg:
        when, title = arg.split("|", 1)
        return when.strip(), title.strip()
    tokens = arg.split()
    if not tokens:
        raise ReminderParseError("Usage: `/remind <when> | <title>`")
    # Greedy: first 1-3 tokens as when if they parse.
    for width in (3, 2, 1):
        if len(tokens) <= width:
            continue
        when = " ".join(tokens[:width])
        title = " ".join(tokens[width:]).strip()
        try:
            parse_when(when)
            if title:
                return when, title
        except ReminderParseError:
            continue
    if len(tokens) >= 2:
        when = tokens[0]
        title = " ".join(tokens[1:])
        parse_when(when)
        return when, title
    raise ReminderParseError("Usage: `/remind <when> | <title>`")


def _remind(workspace_slug: str, arg: str, thread_id: int | None) -> dict[str, Any]:
    try:
        when, title = _parse_remind_arg(arg)
        due = parse_when(when)
    except ReminderParseError as exc:
        return _ok(str(exc), workspace_slug, thread_id, ok=False)
    if not title:
        return _ok("Reminder title is required.", workspace_slug, thread_id, ok=False)
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO reminders(title, notes, workspace_slug, due_at, recurrence, status, created_at)
            VALUES (?, '', ?, ?, 'none', 'pending', ?)
            """,
            (title[:200], workspace_slug, to_iso(due), now_iso()),
        )
        reminder_id = int(cur.lastrowid)
    return _ok(
        f"Reminder #{reminder_id} set for {to_iso(due)}: {title[:200]}",
        workspace_slug,
        thread_id,
    )


def _note(workspace_slug: str, text: str, thread_id: int | None) -> dict[str, Any]:
    if not text:
        return _ok("Usage: `/note <text>`", workspace_slug, thread_id, ok=False)
    append_workspace_note(workspace_slug, text)
    append_daily("note", workspace_slug, text)
    return _ok("Appended note to the workspace file.", workspace_slug, thread_id)


def _calc(expr: str, workspace_slug: str, thread_id: int | None) -> dict[str, Any]:
    if not expr:
        return _ok("Usage: `/calc <expr>`", workspace_slug, thread_id, ok=False)
    try:
        value = safe_eval(expr)
    except MathError as exc:
        return _ok(f"Calc error: {exc}", workspace_slug, thread_id, ok=False)
    return _ok(f"{expr} = {format_decimal(value)}", workspace_slug, thread_id)


def _tools(workspace_slug: str, thread_id: int | None) -> dict[str, Any]:
    with get_db() as conn:
        row = conn.execute(
            "SELECT tool_packs_json FROM workspaces WHERE slug=?",
            (workspace_slug,),
        ).fetchone()
    packs = json.loads(row["tool_packs_json"]) if row else []
    tools = list_tools_for_workspace(packs)
    if not tools:
        return _ok("No tools are active in this workspace.", workspace_slug, thread_id)
    lines = [f"Active tools in `{workspace_slug}` (max {get_settings().max_tools_per_turn}):"]
    lines.extend(f"- `{spec.name}` — {spec.description}" for spec in tools)
    return _ok("\n".join(lines), workspace_slug, thread_id)


async def _status(workspace_slug: str, thread_id: int | None) -> dict[str, Any]:
    settings = get_settings()
    provider = get_provider(settings)
    health = await provider.health()
    gpu = await provider.process_status()
    model = settings.ollama_model or settings.openai_compat_model or "(unset)"
    gpu_txt = "unknown"
    if gpu.get("gpu_percent") is not None:
        vram = gpu.get("size_vram") or 0
        gb = vram / (1024 ** 3)
        gpu_txt = f"{gpu['gpu_percent']}% GPU · {gb:.1f} GB"
        if gpu.get("partial_cpu"):
            gpu_txt += " · partial CPU offload"
    elif not health.get("reachable"):
        gpu_txt = "Ollama unreachable"
    reply = (
        f"Provider: {settings.llm_provider}\n"
        f"Model: {model}\n"
        f"Reachable: {health.get('reachable')}\n"
        f"GPU: {gpu_txt}\n"
        f"NUM_CTX: {settings.num_ctx}\n"
        f"Installed: {', '.join(health.get('models') or []) or '(none)'}"
    )
    return _ok(reply, workspace_slug, thread_id, extra={"gpu_status": gpu})
