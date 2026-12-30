"""FastAPI app: routes, static UI, chat loop, and startup lifecycle."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import ROOT_DIR, get_settings, persist_overrides, refresh_settings
from app.context_builder import approx_tokens, build_context
from app.context_limits import context_range, describe_context, for_model, synced_settings
from app.db import (
    get_db,
    get_workspace,
    init_db,
    list_workspaces,
    now_iso,
    row_to_dict,
    rows_to_dicts,
    today_str,
)
from app.llm import get_provider
from app.llm.base import LLMError, LLMNotConfigured, LLMProvider, LLMUnreachable
from app.llm.thinking import block as thinking_block
from app.memory.fts_store import search_memories
from app.memory.graph import build_graph
from app.memory.markdown_store import (
    PathTraversalError,
    append_daily,
    ensure_layout,
    read_profile,
    resolve_memory_file,
    validate_slug,
    workspace_path,
    write_profile,
    write_workspace,
)
from app.notifier import notifier
from app.router import suggest_workspace
from app.scheduler import reminder_loop
from app.slash_commands import handle_slash, is_slash, search_query
from app.tools.finance_tools import money, money_str, summarize_finance
from app.tools.health_tools import qty_dec, summarize_health
from app.tools.registry import execute_tool, list_tools_for_workspace
from app.tools.scheduler_tools import ReminderParseError, parse_when, to_iso
from app.web_search import MAX_SEARCHES_PER_TURN, fallback_text, model_text

STATIC_DIR = ROOT_DIR / "static"
LAST_CONTEXT: dict[str, Any] = {}
STOP_EVENT: asyncio.Event | None = None
SCHEDULER_TASK: asyncio.Task[None] | None = None
ACTIVE_TURNS = 0  # chat turns that may still call the model
MODEL_TOGGLE: str | None = None  # "load" or "unload" while one is running


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global STOP_EVENT, SCHEDULER_TASK
    ensure_layout()
    init_db()
    refresh_settings()
    STOP_EVENT = asyncio.Event()
    SCHEDULER_TASK = asyncio.create_task(reminder_loop(STOP_EVENT))
    try:
        yield
    finally:
        if STOP_EVENT:
            STOP_EVENT.set()
        if SCHEDULER_TASK:
            SCHEDULER_TASK.cancel()
            try:
                await SCHEDULER_TASK
            except (asyncio.CancelledError, Exception):
                pass


app = FastAPI(title="Local Assistant", lifespan=lifespan)


@app.middleware("http")
async def block_cross_site_writes(request: Request, call_next):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        site = request.headers.get("sec-fetch-site")
        if site and site not in {"same-origin", "none"}:
            return JSONResponse({"detail": "cross-site request blocked"}, status_code=403)
    return await call_next(request)


def _http_slug(slug: str) -> str:
    try:
        return validate_slug(slug)
    except PathTraversalError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)
    workspace_slug: str = "general"
    thread_id: int | None = None


class UnloadRequest(BaseModel):
    model: str | None = Field(default=None, max_length=300)


class SettingsUpdate(BaseModel):
    ollama_model: str | None = None
    ollama_base_url: str | None = None
    num_ctx: int | None = Field(default=None, ge=1)
    auto_switch_workspace: bool | None = None
    ollama_disable_think: bool | None = None
    show_thinking: bool | None = None
    enable_web_search: bool | None = None
    llm_provider: Literal["ollama", "openai_compat"] | None = None


class WorkspaceCreate(BaseModel):
    slug: str
    name: str = Field(..., min_length=1, max_length=80)
    description: str = ""
    system_prompt: str = "You are a helpful local assistant. Be concise."
    tool_packs: list[str] = Field(default_factory=lambda: ["core_memory"])
    color: str = "#6ea8fe"


class WorkspacePatch(BaseModel):
    name: str | None = None
    description: str | None = None
    system_prompt: str | None = None
    tool_packs: list[str] | None = None
    color: str | None = None
    sort_order: int | None = None


class ThreadCreate(BaseModel):
    workspace_slug: str
    title: str = "New chat"


class MemoryCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)
    workspace_slug: str | None = None
    tags: str = ""
    pinned: bool = False


class MemoryFileWrite(BaseModel):
    content: str = Field(..., max_length=100_000)


class IdeaCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    details: str = ""
    workspace_slug: str | None = None
    status: Literal["inbox", "active", "archived"] = "inbox"
    target_date: str | None = None


class IdeaPatch(BaseModel):
    title: str | None = None
    details: str | None = None
    status: Literal["inbox", "active", "archived"] | None = None
    target_date: str | None = None


class ReminderCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    when: str | None = None
    due_at: str | None = None
    notes: str = ""
    workspace_slug: str | None = None
    recurrence: Literal["none", "daily", "weekly", "monthly"] = "none"


class ReminderPatch(BaseModel):
    title: str | None = None
    notes: str | None = None
    due_at: str | None = None
    when: str | None = None
    recurrence: Literal["none", "daily", "weekly", "monthly"] | None = None
    status: Literal["pending", "fired", "snoozed", "done"] | None = None
    workspace_slug: str | None = None


class SnoozeBody(BaseModel):
    duration: Literal["+15m", "+1h", "+1d"] = "+15m"


class HealthCreate(BaseModel):
    category: Literal["meal", "drink", "activity", "sleep", "metric", "note"]
    label: str = Field(..., min_length=1, max_length=120)
    qty: float = 1
    unit: str = ""
    value_kcal: float = 0
    protein_g: float = 0
    duration_min: float = 0
    day: str | None = None


class FinanceCreate(BaseModel):
    kind: Literal["income", "expense", "saving", "planned"]
    amount: float = Field(..., gt=0)
    currency: str | None = None
    category: str = ""
    note: str = ""
    day: str | None = None


# ---------------------------------------------------------------------------
# Chat loop
# ---------------------------------------------------------------------------


def _ensure_thread(workspace_slug: str, thread_id: int | None, title_hint: str) -> int:
    with get_db() as conn:
        if thread_id:
            row = conn.execute(
                "SELECT id, workspace_slug FROM threads WHERE id=?", (thread_id,)
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="thread not found")
            return int(row["id"])
        created = now_iso()
        title = (title_hint or "New chat").strip().splitlines()[0][:80] or "New chat"
        cur = conn.execute(
            """
            INSERT INTO threads(workspace_slug, title, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (workspace_slug, title, created, created),
        )
        return int(cur.lastrowid)


def _save_message(
    thread_id: int,
    workspace_slug: str,
    role: str,
    content: str,
    tool_calls: Any = None,
    tool_name: str | None = None,
    thinking: list[dict[str, str]] | None = None,
) -> int:
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO messages(
                thread_id, workspace_slug, role, content, tool_calls_json, tool_name,
                created_at, thinking_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                thread_id,
                workspace_slug,
                role,
                content,
                json.dumps(tool_calls) if tool_calls else None,
                tool_name,
                now_iso(),
                json.dumps(thinking, ensure_ascii=False) if thinking else None,
            ),
        )
        conn.execute(
            "UPDATE threads SET updated_at=? WHERE id=?",
            (now_iso(), thread_id),
        )
        if role == "user":
            thread = conn.execute(
                "SELECT title FROM threads WHERE id=?", (thread_id,)
            ).fetchone()
            if thread and thread["title"] in {"New chat", "General chat"} or (
                thread and str(thread["title"]).endswith(" chat")
            ):
                hint = (search_query(content) or content.strip().splitlines()[0])[:80]
                if hint and not hint.startswith("/"):
                    conn.execute(
                        "UPDATE threads SET title=? WHERE id=?",
                        (hint, thread_id),
                    )
        return int(cur.lastrowid)


def _tool_result_text(result: dict[str, Any], name: str = "") -> str:
    payload = dict(result)
    payload.pop("_latency_ms", None)
    text = json.dumps(payload, ensure_ascii=False, default=str)
    # Search results are already sized to fit, and the UI reads sources from this JSON.
    return text if name == "web_search" else text[:4000]


def _trace_item(name: str, args: Any, result: dict[str, Any]) -> dict[str, Any]:
    public = dict(result)
    latency = public.pop("_latency_ms", None)
    return {"name": name, "arguments": args, "result": public, "latency_ms": latency}


async def _run_web_search(args: Any, ctx: dict[str, Any], emit: Callable[[dict[str, Any]], None] | None) -> dict[str, Any]:
    if emit:
        emit({"type": "status", "content": "Searching the web"})
    try:
        return await asyncio.to_thread(execute_tool, "web_search", args, ctx)
    finally:
        if emit:
            emit({"type": "status", "content": ""})


def _make_room(messages: list[dict[str, Any]], turn_start: int, debug: dict[str, Any], tools_tok: int) -> int:
    """Drop the oldest history so new search results fit. Returns the new turn_start."""
    cap = debug["num_ctx"] - debug["generation_reserve"]
    total = tools_tok + sum(approx_tokens(m.get("content") or "") + 4 for m in messages)
    while total > cap and turn_start > 1:
        while True:
            total -= approx_tokens(messages.pop(1).get("content") or "") + 4
            turn_start -= 1
            if turn_start <= 1 or messages[1].get("role") == "user":
                break
    return turn_start


async def _gpu_status() -> dict[str, Any]:
    provider = get_provider()
    try:
        return await provider.process_status()
    except Exception:
        return {
            "loaded": False,
            "model": None,
            "gpu_percent": None,
            "partial_cpu": False,
        }


Emit = Callable[[dict[str, Any]], None]


async def _model_step(
    provider: LLMProvider,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    emit: Emit | None,
) -> dict[str, Any]:
    """Run one model call, forwarding thinking live when a listener is attached."""
    while MODEL_TOGGLE == "unload":
        await asyncio.sleep(0.1)
    if emit is None:
        return await provider.chat_with_tools(messages, tools=tools)
    result: dict[str, Any] = {}
    async for event in provider.chat_stream(messages, tools=tools):
        if event.get("type") == "thinking":
            emit({"type": "thinking", "content": event.get("content") or ""})
        elif event.get("type") == "done":
            result = event
    return result


def _empty_reply(thinking: list[dict[str, str]], default: str) -> str:
    if any(item.get("kind") == "thinking" for item in thinking):
        return "(The model stopped while thinking and gave no final reply.)"
    return default


async def run_chat_turn(body: ChatRequest, emit: Emit | None = None) -> dict[str, Any]:
    global ACTIVE_TURNS
    if is_slash(body.message) and not search_query(body.message):
        return await _chat_turn(body, emit)
    ACTIVE_TURNS += 1
    try:
        return await _chat_turn(body, emit)
    finally:
        ACTIVE_TURNS -= 1


async def _chat_turn(body: ChatRequest, emit: Emit | None = None) -> dict[str, Any]:
    settings = await synced_settings()
    workspace_slug = _http_slug(body.workspace_slug)
    with get_db() as conn:
        workspace = get_workspace(conn, workspace_slug)
    if not workspace:
        raise HTTPException(status_code=404, detail="workspace not found")

    query = search_query(body.message)
    thread_id = _ensure_thread(workspace_slug, body.thread_id, query or body.message)

    if is_slash(body.message) and not query:
        result = await handle_slash(body.message, workspace_slug, thread_id)
        new_slug = result.get("workspace_slug") or workspace_slug
        new_thread = result.get("thread_id") or thread_id
        _save_message(thread_id, workspace_slug, "user", body.message)
        _save_message(new_thread, new_slug, "assistant", result["reply"])
        result["thread_id"] = new_thread
        result["workspace_slug"] = new_slug
        result["gpu_status"] = await _gpu_status()
        return result

    suggestion = None if query else suggest_workspace(
        body.message, workspace_slug, workspace.get("tool_packs") or []
    )
    if suggestion and settings.auto_switch_workspace:
        workspace_slug = suggestion["suggested_workspace"]
        with get_db() as conn:
            workspace = get_workspace(conn, workspace_slug) or workspace
        thread_id = _ensure_thread(workspace_slug, None, body.message)
        suggestion = {**suggestion, "auto_switched": True}

    _save_message(thread_id, workspace_slug, "user", body.message)

    provider = get_provider(settings)
    allowance = await provider.thinking_allowance() if settings.model_configured else 0

    ctx = {
        "thread_id": thread_id,
        "workspace_slug": workspace_slug,
        "tool_packs": workspace.get("tool_packs") or [],
    }
    found: dict[str, Any] | None = None
    tool_trace: list[dict[str, Any]] = []
    if query:
        if emit:
            emit({"type": "meta", "thread_id": thread_id, "workspace_slug": workspace_slug, "suggestion": None, "context_debug": None})
        args = {"query": query}
        found = await _run_web_search(args, ctx, emit)
        tool_trace.append(_trace_item("web_search", args, found))
        if found.get("status") != "ok":
            reply = found.get("error") or "Web search failed."
            _save_message(thread_id, workspace_slug, "assistant", reply)
            return {**_chat_payload(reply, thread_id, workspace_slug, [], None, {}), "context_debug": None}

    built = build_context(
        workspace_slug, thread_id, query or body.message,
        thinking_allowance=allowance, web_context=model_text(found) if found else "",
    )
    if found:
        call = {"id": "search_0", "type": "function", "function": {"name": "web_search", "arguments": {"query": query}}}
        _save_message(thread_id, workspace_slug, "assistant", "", tool_calls=[call])
        _save_message(thread_id, workspace_slug, "tool", _tool_result_text(found, "web_search"), tool_name="web_search")
    LAST_CONTEXT.clear()
    LAST_CONTEXT.update(built["debug"])

    messages = list(built["messages"])
    turn_start = max(1, len(messages) - 1)
    tools = built["tools"]
    searches = 0
    next_source = 1
    last_search: dict[str, Any] | None = found
    thinking: list[dict[str, str]] = []
    retries_left_for: dict[str, int] = {}

    if emit:
        emit(
            {
                "type": "meta",
                "thread_id": thread_id,
                "workspace_slug": workspace_slug,
                "suggestion": suggestion,
                "context_debug": built["debug"],
            }
        )

    def finish(reply: str) -> dict[str, Any]:
        _save_message(thread_id, workspace_slug, "assistant", reply, thinking=thinking)
        return _chat_payload(
            reply, thread_id, workspace_slug, tool_trace, suggestion, built["debug"], thinking
        )

    try:
        if found:
            if not settings.model_configured:
                return finish(fallback_text(found, "No model is selected, so I can't summarize these."))
            response = await _model_step(provider, messages, None, emit)
            thinking.extend(response.get("thinking") or [])
            return finish(
                (response.get("content") or "").strip()
                or fallback_text(found, "The model gave no summary.")
            )

        if not settings.model_configured:
            reply = (
                "No model is selected yet. Open Settings, pick an installed Ollama tag, "
                "and save it. Installed tags are listed there after Ollama is running."
            )
            _save_message(thread_id, workspace_slug, "assistant", reply)
            return _chat_payload(
                reply, thread_id, workspace_slug, tool_trace, suggestion, built["debug"]
            )

        for _step in range(settings.max_tool_steps):
            response = await _model_step(provider, messages, tools or None, emit)
            tool_calls = response.get("tool_calls") or []
            content = response.get("content") or ""
            step_thinking = response.get("thinking") or []
            thinking.extend(step_thinking)
            if not tool_calls:
                reply = content.strip() or _empty_reply(step_thinking, "(No reply from the model.)")
                if last_search and not content.strip():
                    reply = fallback_text(last_search, "The model gave no summary.")
                _save_message(thread_id, workspace_slug, "assistant", reply, thinking=thinking)
                return _chat_payload(
                    reply, thread_id, workspace_slug, tool_trace, suggestion, built["debug"], thinking
                )

            if content.strip():
                names = ", ".join(str(call["name"]) for call in tool_calls)
                thinking.append(thinking_block("interim", content.strip(), f"Before calling {names}"))
            if emit:
                emit({"type": "thinking_sync", "thinking": list(thinking)})

            assistant_tool_payload = [
                {
                    "id": call.get("id"),
                    "type": "function",
                    "function": {
                        "name": call["name"],
                        "arguments": call.get("arguments") or {},
                    },
                }
                for call in tool_calls
            ]
            messages.append(
                {
                    "role": "assistant",
                    "content": content,
                    "tool_calls": assistant_tool_payload,
                }
            )
            _save_message(
                thread_id,
                workspace_slug,
                "assistant",
                content,
                tool_calls=assistant_tool_payload,
            )

            for call in tool_calls:
                name = call["name"]
                args = call.get("arguments") or {}
                if isinstance(args, dict) and args.get("_malformed"):
                    result = {
                        "status": "validation_error",
                        "fix": "Arguments were not valid JSON. Retry with a JSON object.",
                    }
                elif name == "web_search":
                    if searches >= MAX_SEARCHES_PER_TURN:
                        result = {"status": "error", "error": "Search limit for this turn reached. Answer now."}
                    else:
                        result = await _run_web_search(args, {**ctx, "web_first_number": next_source}, emit)
                        if result.get("status") != "validation_error":
                            searches += 1
                        if result.get("status") == "ok":
                            last_search = result
                            next_source += len(result["results"])
                elif last_search:
                    result = {
                        "status": "error",
                        "error": "Other tools are paused after a web search. Answer now; the user can ask for this in their next message.",
                    }
                else:
                    result = execute_tool(name, args, ctx)
                    if name == "search_memory" and result.get("hint"):
                        # An empty lookup should move on to the web, not be repeated.
                        tools = [t for t in tools if t["function"]["name"] != "search_memory"]
                if result.get("status") == "validation_error":
                    used = retries_left_for.get(name, 0)
                    retries_left_for[name] = used + 1
                tool_trace.append(_trace_item(name, args, result))
                tool_text = _tool_result_text(result, name)
                shown = model_text(result) if name == "web_search" and result.get("status") != "validation_error" else tool_text
                messages.append(
                    {"role": "tool", "content": shown, "tool_name": name}
                )
                _save_message(
                    thread_id,
                    workspace_slug,
                    "tool",
                    tool_text,
                    tool_name=name,
                )

            if searches:
                # Web pages are untrusted, so no tool that changes local data stays available.
                more = searches < MAX_SEARCHES_PER_TURN and last_search is not None
                tools = [t for t in tools if t["function"]["name"] == "web_search"] if more else []
                tools_tok = approx_tokens(json.dumps(tools)) if tools else 0
                turn_start = _make_room(messages, turn_start, built["debug"], tools_tok)
                if not tools:
                    break

        # Final synthesis after tool steps, without tools to force a text reply.
        final = await _model_step(provider, messages, None, emit)
        step_thinking = final.get("thinking") or []
        thinking.extend(step_thinking)
        reply = (final.get("content") or "").strip() or _empty_reply(step_thinking, "Done.")
        if last_search and not (final.get("content") or "").strip():
            reply = fallback_text(last_search, "The model gave no summary.")
        _save_message(thread_id, workspace_slug, "assistant", reply, thinking=thinking)
        return _chat_payload(
            reply, thread_id, workspace_slug, tool_trace, suggestion, built["debug"], thinking
        )
    except LLMNotConfigured as exc:
        reply = str(exc)
    except LLMUnreachable as exc:
        reply = str(exc)
    except LLMError as exc:
        reply = str(exc)
    except Exception as exc:  # noqa: BLE001
        reply = f"Chat failed: {exc}"

    if last_search:
        reply = fallback_text(last_search, f"The model couldn't summarize these ({reply.rstrip('.')}).")

    _save_message(thread_id, workspace_slug, "assistant", reply, thinking=thinking)
    return _chat_payload(
        reply, thread_id, workspace_slug, tool_trace, suggestion, built["debug"], thinking
    )


def _chat_payload(
    reply: str,
    thread_id: int,
    workspace_slug: str,
    tool_trace: list[dict[str, Any]],
    suggestion: dict[str, Any] | None,
    context_debug: dict[str, Any],
    thinking: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    return {
        "reply": reply,
        "thinking": thinking or [],
        "thread_id": thread_id,
        "workspace_slug": workspace_slug,
        "tool_trace": tool_trace,
        "suggestion": suggestion,
        "context_debug": context_debug,
        "gpu_status": None,
        "slash": False,
    }


# ---------------------------------------------------------------------------
# Health / status / settings
# ---------------------------------------------------------------------------


@app.get("/api/health")
async def api_health() -> dict[str, Any]:
    provider = get_provider()
    health = await provider.health()
    return {
        "ok": True,
        "app": "local-assistant",
        "ollama": health,
        "time": now_iso(),
    }


@app.get("/api/system/status")
async def api_system_status() -> dict[str, Any]:
    settings = get_settings()
    provider = get_provider(settings)
    health = await provider.health()
    gpu = await provider.process_status()
    models = health.get("models") or []
    if health.get("reachable"):
        settings = await synced_settings()
    ctx_range = describe_context(settings)
    return {
        "provider": settings.llm_provider,
        "reachable": bool(health.get("reachable")),
        "error": health.get("error"),
        "ollama_base_url": settings.ollama_base_url,
        "model": settings.ollama_model or settings.openai_compat_model,
        "model_configured": settings.model_configured,
        "installed_models": models,
        "loaded_model": gpu.get("model"),
        "gpu_percent": gpu.get("gpu_percent"),
        "size_vram": gpu.get("size_vram"),
        "size": gpu.get("size"),
        "partial_cpu": gpu.get("partial_cpu"),
        "can_toggle_model": bool(getattr(provider, "can_toggle_model", False)),
        "num_ctx": settings.num_ctx,
        "ctx_min": ctx_range["min"],
        "ctx_max": ctx_range["max"],
        "ctx_max_known": ctx_range["known"],
        "num_predict": settings.num_predict,
        "enable_web_search": settings.enable_web_search,
        "semantic_search_enabled": settings.semantic_search_enabled,
        "auto_switch_workspace": settings.auto_switch_workspace,
        "ollama_disable_think": settings.ollama_disable_think,
        "show_thinking": settings.show_thinking,
        "needs_setup": not settings.model_configured,
    }


async def _toggle_model(action: str, model: str | None = None) -> dict[str, Any]:
    global MODEL_TOGGLE
    if MODEL_TOGGLE:
        raise HTTPException(status_code=409, detail=f"The model is already {MODEL_TOGGLE}ing.")
    if ACTIVE_TURNS:
        raise HTTPException(
            status_code=409, detail=f"Wait for the reply to finish, or stop it, before you {action} the model."
        )
    MODEL_TOGGLE = action
    try:
        provider = get_provider(await synced_settings())
        if not getattr(provider, "can_toggle_model", False):
            raise HTTPException(
                status_code=400, detail="Loading and unloading the model by hand needs Ollama."
            )
        if action == "load":
            await provider.load_model()
        else:
            await provider.unload_model(model)
    except LLMNotConfigured as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    finally:
        MODEL_TOGGLE = None
    return await api_system_status()


@app.post("/api/system/model/load")
async def api_load_model() -> dict[str, Any]:
    return await _toggle_model("load")


@app.post("/api/system/model/unload")
async def api_unload_model(body: UnloadRequest | None = None) -> dict[str, Any]:
    return await _toggle_model("unload", body.model if body else None)


@app.get("/api/settings")
async def api_get_settings() -> dict[str, Any]:
    settings = await synced_settings()
    return {
        "llm_provider": settings.llm_provider,
        "ollama_base_url": settings.ollama_base_url,
        "ollama_model": settings.ollama_model,
        "num_ctx": settings.num_ctx,
        "auto_switch_workspace": settings.auto_switch_workspace,
        "ollama_disable_think": settings.ollama_disable_think,
        "show_thinking": settings.show_thinking,
        "enable_web_search": settings.enable_web_search,
        "semantic_search_enabled": settings.semantic_search_enabled,
        "default_currency": settings.default_currency,
    }


@app.post("/api/settings")
async def api_post_settings(body: SettingsUpdate) -> dict[str, Any]:
    updates: dict[str, Any] = {}
    data = body.model_dump(exclude_none=True)
    mapping = {
        "ollama_model": "OLLAMA_MODEL",
        "ollama_base_url": "OLLAMA_BASE_URL",
        "num_ctx": "NUM_CTX",
        "auto_switch_workspace": "AUTO_SWITCH_WORKSPACE",
        "ollama_disable_think": "OLLAMA_DISABLE_THINK",
        "show_thinking": "SHOW_THINKING",
        "enable_web_search": "ENABLE_WEB_SEARCH",
        "llm_provider": "LLM_PROVIDER",
    }
    for key, env_key in mapping.items():
        if key in data:
            updates[env_key] = data[key]
    if "OLLAMA_BASE_URL" in updates:
        url = str(updates["OLLAMA_BASE_URL"])
        if not (url.startswith("http://") or url.startswith("https://")):
            raise HTTPException(status_code=400, detail="Ollama URL must be http(s)")
    if "NUM_CTX" in updates:
        target = for_model(
            get_settings(), data.get("ollama_model"), data.get("ollama_base_url"), data.get("llm_provider")
        )
        allowed = await context_range(target)
        if not allowed["min"] <= updates["NUM_CTX"] <= allowed["max"]:
            who = allowed["model"] or "this setup"
            raise HTTPException(
                status_code=400,
                detail=f"Context size for {who} must be between {allowed['min']:,} and {allowed['max']:,} tokens",
            )
    persist_overrides(updates)
    return await api_get_settings()


@app.get("/api/audit-logs")
async def api_audit_logs(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, ts, thread_id, workspace_slug, tool_name, args_json,
                   result_json, success, latency_ms
            FROM tool_audit_log ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return {"items": rows_to_dicts(rows)}


@app.get("/api/context/limits")
async def api_context_limits(model: str | None = None) -> dict[str, Any]:
    return await context_range(for_model(get_settings(), model))


@app.get("/api/context/last")
async def api_last_context() -> dict[str, Any]:
    return LAST_CONTEXT or {}


# ---------------------------------------------------------------------------
# Workspaces / threads
# ---------------------------------------------------------------------------


@app.get("/api/workspaces")
async def api_list_workspaces() -> dict[str, Any]:
    with get_db() as conn:
        items = list_workspaces(conn)
        for item in items:
            tools = list_tools_for_workspace(item.get("tool_packs") or [])
            item["active_tools"] = [spec.name for spec in tools]
    return {"items": items}


@app.post("/api/workspaces")
async def api_create_workspace(body: WorkspaceCreate) -> dict[str, Any]:
    slug = _http_slug(body.slug)
    with get_db() as conn:
        exists = conn.execute("SELECT slug FROM workspaces WHERE slug=?", (slug,)).fetchone()
        if exists:
            raise HTTPException(status_code=409, detail="workspace already exists")
        max_order = conn.execute(
            "SELECT COALESCE(MAX(sort_order), 0) AS n FROM workspaces"
        ).fetchone()["n"]
        conn.execute(
            """
            INSERT INTO workspaces(
                slug, name, description, system_prompt, tool_packs_json,
                color, sort_order, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                slug,
                body.name.strip(),
                body.description.strip(),
                body.system_prompt.strip(),
                json.dumps(body.tool_packs),
                body.color,
                int(max_order) + 1,
                now_iso(),
            ),
        )
        conn.execute(
            """
            INSERT INTO threads(workspace_slug, title, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (slug, f"{body.name.strip()} chat", now_iso(), now_iso()),
        )
        item = get_workspace(conn, slug)
    workspace_path(slug)
    return item or {}


@app.patch("/api/workspaces/{slug}")
async def api_patch_workspace(slug: str, body: WorkspacePatch) -> dict[str, Any]:
    slug = _http_slug(slug)
    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(status_code=400, detail="no changes")
    mapping = {
        "name": "name",
        "description": "description",
        "system_prompt": "system_prompt",
        "color": "color",
        "sort_order": "sort_order",
    }
    sets = []
    values: list[Any] = []
    for key, column in mapping.items():
        if key in fields:
            sets.append(f"{column}=?")
            values.append(fields[key])
    if "tool_packs" in fields:
        sets.append("tool_packs_json=?")
        values.append(json.dumps(fields["tool_packs"]))
    values.append(slug)
    with get_db() as conn:
        cur = conn.execute(
            f"UPDATE workspaces SET {', '.join(sets)} WHERE slug=?",
            values,
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="workspace not found")
        item = get_workspace(conn, slug)
    return item or {}


@app.delete("/api/workspaces/{slug}")
async def api_delete_workspace(slug: str) -> dict[str, Any]:
    slug = _http_slug(slug)
    with get_db() as conn:
        count = conn.execute("SELECT COUNT(*) AS n FROM workspaces").fetchone()["n"]
        if count <= 1:
            raise HTTPException(status_code=400, detail="cannot delete the last workspace")
        cur = conn.execute("DELETE FROM workspaces WHERE slug=?", (slug,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="workspace not found")
    return {"ok": True, "slug": slug}


@app.get("/api/threads")
async def api_list_threads(workspace: str = Query(...)) -> dict[str, Any]:
    slug = _http_slug(workspace)
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, workspace_slug, title, created_at, updated_at
            FROM threads WHERE workspace_slug=?
            ORDER BY updated_at DESC, id DESC
            """,
            (slug,),
        ).fetchall()
    return {"items": rows_to_dicts(rows)}


@app.post("/api/threads")
async def api_create_thread(body: ThreadCreate) -> dict[str, Any]:
    slug = _http_slug(body.workspace_slug)
    created = now_iso()
    with get_db() as conn:
        if not get_workspace(conn, slug):
            raise HTTPException(status_code=404, detail="workspace not found")
        cur = conn.execute(
            """
            INSERT INTO threads(workspace_slug, title, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (slug, body.title[:120] or "New chat", created, created),
        )
        thread_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM threads WHERE id=?", (thread_id,)).fetchone()
    return row_to_dict(row) or {}


@app.delete("/api/threads/{thread_id}")
async def api_delete_thread(thread_id: int) -> dict[str, Any]:
    with get_db() as conn:
        cur = conn.execute("DELETE FROM threads WHERE id=?", (thread_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="thread not found")
    return {"ok": True, "id": thread_id}


@app.get("/api/threads/{thread_id}/messages")
async def api_thread_messages(thread_id: int) -> dict[str, Any]:
    with get_db() as conn:
        thread = conn.execute("SELECT * FROM threads WHERE id=?", (thread_id,)).fetchone()
        if not thread:
            raise HTTPException(status_code=404, detail="thread not found")
        rows = conn.execute(
            """
            SELECT id, thread_id, workspace_slug, role, content, tool_calls_json,
                   tool_name, created_at, thinking_json
            FROM messages WHERE thread_id=? ORDER BY id ASC
            """,
            (thread_id,),
        ).fetchall()
    items = rows_to_dicts(rows)
    for item in items:
        raw = item.pop("thinking_json", None)
        try:
            item["thinking"] = json.loads(raw) if raw else []
        except json.JSONDecodeError:
            item["thinking"] = []
    return {"thread": row_to_dict(thread), "items": items}


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------


@app.post("/api/chat")
async def api_chat(body: ChatRequest) -> dict[str, Any]:
    payload = await run_chat_turn(body)
    payload["gpu_status"] = await _gpu_status()
    return payload


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event)}\n\n"


@app.post("/api/chat/stream")
async def api_chat_stream(body: ChatRequest) -> StreamingResponse:
    async def events():
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        turn = asyncio.create_task(run_chat_turn(body, emit=queue.put_nowait))
        turn.add_done_callback(lambda _task: queue.put_nowait(None))
        sent_meta = False
        try:
            while (event := await queue.get()) is not None:
                sent_meta = sent_meta or event["type"] == "meta"
                yield _sse(event)
            payload = turn.result()
        finally:
            if not turn.done():
                turn.cancel()

        payload["gpu_status"] = await _gpu_status()
        if not sent_meta:
            yield _sse({'type': 'meta', 'thread_id': payload['thread_id'], 'workspace_slug': payload['workspace_slug'], 'suggestion': payload.get('suggestion'), 'context_debug': payload.get('context_debug')})
        if payload.get("thinking"):
            yield _sse({"type": "thinking_sync", "thinking": payload["thinking"]})
        if payload.get("tool_trace"):
            yield _sse({'type': 'tools', 'tool_trace': payload['tool_trace']})

        reply = payload.get("reply") or ""
        step = 24
        for i in range(0, len(reply), step):
            yield _sse({'type': 'token', 'content': reply[i : i + step]})
            await asyncio.sleep(0)
        yield _sse({'type': 'done', **payload})

    return StreamingResponse(events(), media_type="text/event-stream")


# ---------------------------------------------------------------------------
# Memories
# ---------------------------------------------------------------------------


@app.get("/api/memories")
async def api_list_memories(
    workspace: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    with get_db() as conn:
        if workspace:
            slug = _http_slug(workspace)
            rows = conn.execute(
                """
                SELECT id, workspace_slug, content, tags, pinned, created_at
                FROM memories
                WHERE workspace_slug=? OR workspace_slug IS NULL
                ORDER BY pinned DESC, id DESC LIMIT ?
                """,
                (slug, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, workspace_slug, content, tags, pinned, created_at
                FROM memories ORDER BY pinned DESC, id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
    return {"items": rows_to_dicts(rows)}


@app.post("/api/memories")
async def api_create_memory(body: MemoryCreate) -> dict[str, Any]:
    slug = _http_slug(body.workspace_slug) if body.workspace_slug else None
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO memories(workspace_slug, content, tags, pinned, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (slug, body.content.strip(), body.tags.strip(), int(body.pinned), now_iso()),
        )
        memory_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
    append_daily("memory", slug, body.content.strip())
    return row_to_dict(row) or {}


@app.delete("/api/memories/{memory_id}")
async def api_delete_memory(memory_id: int) -> dict[str, Any]:
    with get_db() as conn:
        cur = conn.execute("DELETE FROM memories WHERE id=?", (memory_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="memory not found")
    return {"ok": True, "id": memory_id}


@app.get("/api/memories/search")
async def api_search_memories(
    q: str = "",
    workspace: str | None = None,
) -> dict[str, Any]:
    slug = _http_slug(workspace) if workspace else None
    with get_db() as conn:
        hits = search_memories(conn, q, workspace=slug, limit=20)
    return {"items": hits}


@app.get("/api/memories/graph")
async def api_memory_graph(workspace: str | None = None) -> dict[str, Any]:
    slug = _http_slug(workspace) if workspace else None
    with get_db() as conn:
        return build_graph(conn, slug)


@app.get("/api/memory-files/{name:path}")
async def api_read_memory_file(name: str) -> dict[str, Any]:
    try:
        path = resolve_memory_file(name)
    except PathTraversalError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"name": name, "content": path.read_text(encoding="utf-8")}


@app.put("/api/memory-files/{name:path}")
async def api_write_memory_file(name: str, body: MemoryFileWrite) -> dict[str, Any]:
    try:
        path = resolve_memory_file(name)
    except PathTraversalError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if path.name == "PROFILE.md":
        write_profile(body.content)
    else:
        write_workspace(path.stem, body.content)
    return {"ok": True, "name": name}


# ---------------------------------------------------------------------------
# Ideas
# ---------------------------------------------------------------------------


@app.get("/api/ideas")
async def api_list_ideas(
    workspace: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    clauses = ["1=1"]
    params: list[Any] = []
    if workspace:
        clauses.append("workspace_slug=?")
        params.append(_http_slug(workspace))
    if status and status != "all":
        clauses.append("status=?")
        params.append(status)
    with get_db() as conn:
        rows = conn.execute(
            f"""
            SELECT id, workspace_slug, title, details, status, target_date, created_at
            FROM ideas WHERE {' AND '.join(clauses)}
            ORDER BY id DESC LIMIT 100
            """,
            params,
        ).fetchall()
    return {"items": rows_to_dicts(rows)}


@app.post("/api/ideas")
async def api_create_idea(body: IdeaCreate) -> dict[str, Any]:
    slug = _http_slug(body.workspace_slug) if body.workspace_slug else None
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO ideas(workspace_slug, title, details, status, target_date, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (slug, body.title.strip(), body.details.strip(), body.status, body.target_date, now_iso()),
        )
        idea_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM ideas WHERE id=?", (idea_id,)).fetchone()
    append_daily("idea", slug, body.title.strip())
    return row_to_dict(row) or {}


@app.patch("/api/ideas/{idea_id}")
async def api_patch_idea(idea_id: int, body: IdeaPatch) -> dict[str, Any]:
    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(status_code=400, detail="no changes")
    sets = ", ".join(f"{key}=?" for key in fields)
    values = list(fields.values()) + [idea_id]
    with get_db() as conn:
        cur = conn.execute(f"UPDATE ideas SET {sets} WHERE id=?", values)
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="idea not found")
        row = conn.execute("SELECT * FROM ideas WHERE id=?", (idea_id,)).fetchone()
    return row_to_dict(row) or {}


@app.delete("/api/ideas/{idea_id}")
async def api_delete_idea(idea_id: int) -> dict[str, Any]:
    with get_db() as conn:
        cur = conn.execute("DELETE FROM ideas WHERE id=?", (idea_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="idea not found")
    return {"ok": True, "id": idea_id}


# ---------------------------------------------------------------------------
# Reminders
# ---------------------------------------------------------------------------


def _resolve_due(when: str | None, due_at: str | None) -> str:
    if due_at:
        try:
            datetime.fromisoformat(due_at)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="invalid due_at") from exc
        return due_at
    if when:
        try:
            return to_iso(parse_when(when))
        except ReminderParseError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    raise HTTPException(status_code=400, detail="when or due_at is required")


@app.get("/api/reminders")
async def api_list_reminders(status: str | None = None) -> dict[str, Any]:
    with get_db() as conn:
        if status and status != "all":
            rows = conn.execute(
                """
                SELECT * FROM reminders WHERE status=?
                ORDER BY due_at ASC
                """,
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM reminders ORDER BY due_at ASC"
            ).fetchall()
        pending = conn.execute(
            """
            SELECT COUNT(*) AS n FROM reminders
            WHERE status IN ('pending', 'snoozed', 'fired')
            """
        ).fetchone()["n"]
    return {"items": rows_to_dicts(rows), "pending_count": pending}


@app.post("/api/reminders")
async def api_create_reminder(body: ReminderCreate) -> dict[str, Any]:
    due = _resolve_due(body.when, body.due_at)
    slug = _http_slug(body.workspace_slug) if body.workspace_slug else None
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO reminders(title, notes, workspace_slug, due_at, recurrence, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (body.title.strip(), body.notes.strip(), slug, due, body.recurrence, now_iso()),
        )
        reminder_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM reminders WHERE id=?", (reminder_id,)).fetchone()
    return row_to_dict(row) or {}


@app.patch("/api/reminders/{reminder_id}")
async def api_patch_reminder(reminder_id: int, body: ReminderPatch) -> dict[str, Any]:
    fields = body.model_dump(exclude_none=True)
    if "when" in fields:
        fields["due_at"] = _resolve_due(fields.pop("when"), fields.get("due_at"))
    if not fields:
        raise HTTPException(status_code=400, detail="no changes")
    if "workspace_slug" in fields and fields["workspace_slug"]:
        fields["workspace_slug"] = _http_slug(fields["workspace_slug"])
    sets = ", ".join(f"{key}=?" for key in fields)
    values = list(fields.values()) + [reminder_id]
    with get_db() as conn:
        cur = conn.execute(f"UPDATE reminders SET {sets} WHERE id=?", values)
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="reminder not found")
        row = conn.execute("SELECT * FROM reminders WHERE id=?", (reminder_id,)).fetchone()
    return row_to_dict(row) or {}


@app.delete("/api/reminders/{reminder_id}")
async def api_delete_reminder(reminder_id: int) -> dict[str, Any]:
    with get_db() as conn:
        cur = conn.execute("DELETE FROM reminders WHERE id=?", (reminder_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="reminder not found")
    return {"ok": True, "id": reminder_id}


@app.post("/api/reminders/{reminder_id}/snooze")
async def api_snooze_reminder(reminder_id: int, body: SnoozeBody | None = None) -> dict[str, Any]:
    duration = body.duration if body else "+15m"
    due = to_iso(parse_when(duration))
    with get_db() as conn:
        cur = conn.execute(
            """
            UPDATE reminders
            SET status='pending', due_at=?, notified_at=NULL
            WHERE id=?
            """,
            (due, reminder_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="reminder not found")
        row = conn.execute("SELECT * FROM reminders WHERE id=?", (reminder_id,)).fetchone()
    return row_to_dict(row) or {}


@app.post("/api/reminders/{reminder_id}/done")
async def api_done_reminder(reminder_id: int) -> dict[str, Any]:
    with get_db() as conn:
        cur = conn.execute(
            "UPDATE reminders SET status='done' WHERE id=?",
            (reminder_id,),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="reminder not found")
        row = conn.execute("SELECT * FROM reminders WHERE id=?", (reminder_id,)).fetchone()
    return row_to_dict(row) or {}


# ---------------------------------------------------------------------------
# Health / finance logs
# ---------------------------------------------------------------------------


@app.get("/api/health-logs")
async def api_list_health_logs(day: str | None = None) -> dict[str, Any]:
    target = day or today_str()
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT * FROM health_logs WHERE day=? ORDER BY id DESC
            """,
            (target,),
        ).fetchall()
    return {"day": target, "items": rows_to_dicts(rows)}


@app.post("/api/health-logs")
async def api_create_health_log(body: HealthCreate) -> dict[str, Any]:
    day = body.day or today_str()
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO health_logs(
                ts, day, category, label, qty, unit, value_kcal, protein_g, duration_min, meta_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now_iso(),
                day,
                body.category,
                body.label.strip(),
                float(qty_dec(body.qty)),
                body.unit.strip(),
                float(qty_dec(body.value_kcal)),
                float(qty_dec(body.protein_g)),
                float(qty_dec(body.duration_min)),
                None,
            ),
        )
        entry_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM health_logs WHERE id=?", (entry_id,)).fetchone()
    return row_to_dict(row) or {}


@app.delete("/api/health-logs/{entry_id}")
async def api_delete_health_log(entry_id: int) -> dict[str, Any]:
    with get_db() as conn:
        cur = conn.execute("DELETE FROM health_logs WHERE id=?", (entry_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="entry not found")
    return {"ok": True, "id": entry_id}


@app.get("/api/health-logs/summary")
async def api_health_summary(day: str | None = None) -> dict[str, Any]:
    return summarize_health(day)


@app.get("/api/finance-logs")
async def api_list_finance_logs(period: str = "month") -> dict[str, Any]:
    today = today_str()
    with get_db() as conn:
        if period == "day":
            rows = conn.execute(
                "SELECT * FROM finance_logs WHERE day=? ORDER BY id DESC",
                (today,),
            ).fetchall()
        elif period == "all":
            rows = conn.execute(
                "SELECT * FROM finance_logs ORDER BY id DESC LIMIT 200"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM finance_logs WHERE day LIKE ? ORDER BY id DESC",
                (today[:7] + "%",),
            ).fetchall()
    items = rows_to_dicts(rows)
    for item in items:
        item["amount"] = money_str(item["amount"])
    return {"period": period, "items": items}


@app.post("/api/finance-logs")
async def api_create_finance_log(body: FinanceCreate) -> dict[str, Any]:
    amount = money(body.amount)
    day = body.day or today_str()
    currency = (body.currency or get_settings().default_currency).upper()
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO finance_logs(ts, day, kind, amount, currency, category, note)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now_iso(),
                day,
                body.kind,
                float(amount),
                currency,
                body.category.strip(),
                body.note.strip(),
            ),
        )
        entry_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM finance_logs WHERE id=?", (entry_id,)).fetchone()
    item = row_to_dict(row) or {}
    item["amount"] = money_str(item.get("amount"))
    return item


@app.delete("/api/finance-logs/{entry_id}")
async def api_delete_finance_log(entry_id: int) -> dict[str, Any]:
    with get_db() as conn:
        cur = conn.execute("DELETE FROM finance_logs WHERE id=?", (entry_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="entry not found")
    return {"ok": True, "id": entry_id}


@app.get("/api/finance-logs/summary")
async def api_finance_summary(period: str = "month") -> dict[str, Any]:
    if period not in {"day", "month", "all"}:
        raise HTTPException(status_code=400, detail="period must be day, month, or all")
    return summarize_finance(period)


# ---------------------------------------------------------------------------
# SSE reminders
# ---------------------------------------------------------------------------


@app.get("/api/events")
async def api_events() -> StreamingResponse:
    queue = notifier.subscribe()

    async def gen():
        try:
            yield f"data: {json.dumps({'type': 'hello', 'time': now_iso()})}\n\n"
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=20)
                    yield f"data: {json.dumps(event)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            notifier.unsubscribe(queue)

    return StreamingResponse(gen(), media_type="text/event-stream")


# ---------------------------------------------------------------------------
# Static UI
# ---------------------------------------------------------------------------


@app.get("/")
async def index() -> HTMLResponse:
    page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    if get_settings().enable_web_search:
        # Known before the first paint, so the home screen copy does not flicker.
        page = page.replace("<body>", '<body class="web-on">', 1)
    return HTMLResponse(page)


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
