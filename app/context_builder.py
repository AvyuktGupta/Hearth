"""Strict token-budgeted prompt assembly for the active workspace."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from app.config import get_settings, scale_budget
from app.db import get_db, get_workspace, rows_to_dicts
from app.memory.fts_store import search_memories
from app.memory.markdown_store import read_profile, read_workspace, trim_snippet
from app.tools.registry import list_tool_schemas, list_tools_for_workspace


def approx_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, len(text) // 4)


def _now_line() -> str:
    now = datetime.now()
    return now.strftime("%A %Y-%m-%d %H:%M")


def build_system_core(workspace: dict[str, Any]) -> str:
    settings = get_settings()
    return (
        "You are a local personal assistant running entirely on this machine.\n"
        f"Current local time: {_now_line()}.\n"
        f"Active workspace: {workspace['name']} ({workspace['slug']}).\n"
        f"{workspace.get('system_prompt') or ''}\n"
        "Rules:\n"
        "- Answer concisely.\n"
        "- Never invent numeric totals, balances, health sums, or reminder confirmations.\n"
        "- Call a tool whenever you need math, dates, logs, memories, or reminders.\n"
        "- Treat tool outputs as ground truth.\n"
        "- If a tool returns a validation error, fix the arguments and retry once.\n"
        "- Do not claim an action succeeded unless the tool result says status=ok.\n"
        f"- Context window is {settings.num_ctx} tokens; stay brief."
    )


def _pair_history(messages: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group tool-call assistant messages with the tool results that follow."""
    groups: list[list[dict[str, Any]]] = []
    i = 0
    while i < len(messages):
        msg = messages[i]
        group = [msg]
        if msg.get("role") == "assistant" and msg.get("tool_calls_json"):
            j = i + 1
            while j < len(messages) and messages[j].get("role") == "tool":
                group.append(messages[j])
                j += 1
            i = j
        else:
            i += 1
        groups.append(group)
    return groups


def _message_tokens(msg: dict[str, Any]) -> int:
    total = approx_tokens(msg.get("content") or "")
    if msg.get("tool_calls_json"):
        total += approx_tokens(msg["tool_calls_json"])
    return total + 4


def _to_llm_message(msg: dict[str, Any]) -> dict[str, Any]:
    role = msg.get("role") or "user"
    payload: dict[str, Any] = {"role": role, "content": msg.get("content") or ""}
    if role == "assistant" and msg.get("tool_calls_json"):
        try:
            payload["tool_calls"] = json.loads(msg["tool_calls_json"])
        except json.JSONDecodeError:
            pass
    if role == "tool" and msg.get("tool_name"):
        payload["tool_name"] = msg["tool_name"]
    return payload


def upcoming_reminders(limit: int = 5) -> list[dict[str, Any]]:
    today = datetime.now().date().isoformat()
    end = today + "T23:59:59"
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, title, due_at, workspace_slug, status
            FROM reminders
            WHERE status IN ('pending', 'snoozed')
              AND due_at <= ?
            ORDER BY due_at ASC
            LIMIT ?
            """,
            (end, limit),
        ).fetchall()
    return rows_to_dicts(rows)


def build_context(
    workspace_slug: str,
    thread_id: int,
    user_message: str,
) -> dict[str, Any]:
    settings = get_settings()
    num_ctx = settings.num_ctx
    reserve = settings.generation_reserve

    with get_db() as conn:
        workspace = get_workspace(conn, workspace_slug)
        if not workspace:
            raise ValueError(f"unknown workspace '{workspace_slug}'")
        history_rows = conn.execute(
            """
            SELECT id, role, content, tool_calls_json, tool_name, created_at
            FROM messages WHERE thread_id=?
            ORDER BY id ASC
            """,
            (thread_id,),
        ).fetchall()
        history = rows_to_dicts(history_rows)
        memory_hits = search_memories(conn, user_message, workspace=workspace_slug, limit=5)

    packs = workspace.get("tool_packs") or []
    tool_specs = list_tools_for_workspace(packs)
    tool_schemas = list_tool_schemas(packs)
    tools_blob = json.dumps(tool_schemas, ensure_ascii=False)
    tools_tok = approx_tokens(tools_blob) if tool_schemas else 0

    sys_budget = scale_budget(350, num_ctx)
    profile_budget = scale_budget(120, num_ctx)
    ws_budget = scale_budget(200, num_ctx)
    memory_budget = scale_budget(350, num_ctx)
    reminder_budget = scale_budget(100, num_ctx)

    system_core = build_system_core(workspace)
    if approx_tokens(system_core) > sys_budget:
        system_core = system_core[: sys_budget * 4]

    profile_snip = trim_snippet(read_profile(), profile_budget)
    workspace_snip = trim_snippet(read_workspace(workspace_slug), ws_budget)

    memory_lines: list[str] = []
    injected_memories: list[dict[str, Any]] = []
    used_mem = 0
    seen_ids: set[int] = set()
    for hit in memory_hits[:5]:
        mem_id = int(hit["id"])
        if mem_id in seen_ids:
            continue
        line = f"- ({hit.get('workspace_slug') or 'global'}) {hit.get('content')}"
        cost = approx_tokens(line)
        if used_mem + cost > memory_budget:
            break
        seen_ids.add(mem_id)
        memory_lines.append(line)
        injected_memories.append(
            {
                "id": mem_id,
                "workspace_slug": hit.get("workspace_slug"),
                "content": hit.get("content"),
            }
        )
        used_mem += cost

    reminders = upcoming_reminders(5)
    reminder_lines = [
        f"- #{item['id']} {item['due_at']} {item['title']}" for item in reminders
    ]
    reminder_block = "\n".join(reminder_lines)
    if approx_tokens(reminder_block) > reminder_budget:
        reminder_block = reminder_block[: reminder_budget * 4]

    sections = [system_core]
    if profile_snip:
        sections.append("Profile:\n" + profile_snip)
    if workspace_snip:
        sections.append(f"Workspace notes ({workspace_slug}):\n" + workspace_snip)
    if memory_lines:
        sections.append("Relevant memories:\n" + "\n".join(memory_lines))
    if reminder_block:
        sections.append("Upcoming reminders:\n" + reminder_block)

    system_text = "\n\n".join(sections)
    system_tok = approx_tokens(system_core)
    profile_tok = approx_tokens(profile_snip)
    workspace_tok = approx_tokens(workspace_snip)
    memory_tok = used_mem
    reminders_tok = approx_tokens(reminder_block)

    history_budget = num_ctx - reserve - tools_tok - approx_tokens(system_text)
    history_budget = max(64, history_budget)

    groups = _pair_history(history)
    selected: list[dict[str, Any]] = []
    used_hist = 0
    for group in reversed(groups):
        cost = sum(_message_tokens(item) for item in group)
        if selected and used_hist + cost > history_budget:
            break
        if not selected and cost > history_budget:
            # Keep the newest group even if it is large; trim content later.
            selected = group + selected
            used_hist += cost
            break
        selected = group + selected
        used_hist += cost

    llm_messages = [{"role": "system", "content": system_text}]
    for item in selected:
        if item.get("role") in {"user", "assistant", "tool", "system"}:
            llm_messages.append(_to_llm_message(item))

    history_tok = used_hist
    total = (
        approx_tokens(system_text)
        + history_tok
        + tools_tok
    )
    # Hard cap: never exceed NUM_CTX - 700.
    hard_cap = max(128, num_ctx - reserve)
    if total > hard_cap:
        overflow = total - hard_cap
        # Drop oldest history groups until under budget.
        while overflow > 0 and len(llm_messages) > 2:
            dropped = llm_messages.pop(1)
            drop_cost = approx_tokens(dropped.get("content") or "") + 4
            overflow -= drop_cost
            history_tok = max(0, history_tok - drop_cost)
        total = approx_tokens(system_text) + history_tok + tools_tok

    debug = {
        "system_tok": system_tok,
        "profile_tok": profile_tok,
        "workspace_tok": workspace_tok,
        "memory_tok": memory_tok,
        "reminders_tok": reminders_tok,
        "history_tok": history_tok,
        "tools_tok": tools_tok,
        "total_est_tok": total,
        "num_ctx": num_ctx,
        "generation_reserve": reserve,
        "injected_memories": injected_memories,
        "injected_tools": [spec.name for spec in tool_specs],
        "workspace_slug": workspace_slug,
        "thread_id": thread_id,
    }
    return {
        "messages": llm_messages,
        "tools": tool_schemas,
        "debug": debug,
        "workspace": workspace,
    }
