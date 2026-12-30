#!/usr/bin/env python3
"""Offline smoke tests. Must pass with no Ollama server running."""

from __future__ import annotations

import asyncio
import os
import sqlite3
import sys
import tempfile
import time
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="assistant-smoke-"))
os.environ["DATA_DIR"] = str(TMP)
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:9"
os.environ["OLLAMA_MODEL"] = ""
os.environ["NUM_CTX"] = "4096"
os.environ["ENABLE_WEB_SEARCH"] = "true"
os.environ["KEENABLE_API_KEY"] = ""
os.environ["TAVILY_API_KEY"] = ""

from app.config import refresh_settings  # noqa: E402
from app.context_builder import build_context  # noqa: E402
from app.db import connect, get_db, init_db, list_workspaces, now_iso  # noqa: E402
from app.llm.ollama_provider import OllamaProvider  # noqa: E402
from app.memory.fts_store import sanitize_fts_query, search_memories  # noqa: E402
from app.memory.markdown_store import PathTraversalError, ensure_layout, validate_slug  # noqa: E402
from app.router import suggest_workspace  # noqa: E402
from app.scheduler import fire_due_reminders  # noqa: E402
from app.tools.finance_tools import add_finance_entry, money, summarize_finance  # noqa: E402
from app.tools.health_tools import add_health_entry, summarize_health  # noqa: E402
from app.tools.math_tool import MathError, safe_eval  # noqa: E402
from app.tools.registry import execute_tool, list_tools_for_workspace  # noqa: E402
from app.tools.scheduler_tools import parse_when  # noqa: E402
from app.tools.finance_tools import AddFinanceArgs  # noqa: E402
from app.tools.health_tools import AddHealthArgs  # noqa: E402


FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  PASS  {name}")
    else:
        msg = f"{name}: {detail}" if detail else name
        FAILURES.append(msg)
        print(f"  FAIL  {msg}")


def setup() -> None:
    ensure_layout()
    init_db()
    refresh_settings()


def test_db_wal_fts() -> None:
    print("DB / WAL / FTS5")
    conn = connect()
    try:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        check("WAL mode", str(mode).lower() == "wal", str(mode))
        fk = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        check("foreign keys", int(fk) == 1, str(fk))
        conn.execute(
            "INSERT INTO memories(workspace_slug, content, tags, pinned, created_at) VALUES (?, ?, ?, 0, ?)",
            ("general", "C++ pointers and memory layout", "cpp", now_iso()),
        )
        conn.commit()
        fts_count = conn.execute("SELECT COUNT(*) FROM memories_fts").fetchone()[0]
        check("FTS insert trigger", fts_count >= 1, str(fts_count))
        tricky = '"C++ pointers? (test): -bad"'
        sanitized = sanitize_fts_query(tricky)
        check("FTS sanitizer emits tokens", "pointers" in sanitized, sanitized)
        try:
            hits = search_memories(conn, tricky, workspace="general", limit=5)
            check("tricky FTS query does not throw", True)
            check("tricky FTS query finds row", any("pointers" in (h.get("content") or "") for h in hits), str(hits))
        except sqlite3.OperationalError as exc:
            check("tricky FTS query does not throw", False, str(exc))
        conn.execute("UPDATE memories SET content=? WHERE content LIKE 'C++%'", ("C++ pointers updated",))
        conn.commit()
        updated = conn.execute(
            "SELECT content FROM memories_fts WHERE memories_fts MATCH '\"updated\"'"
        ).fetchall()
        check("FTS update trigger", len(updated) >= 1, str(updated))
        conn.execute("DELETE FROM memories WHERE content LIKE 'C++%'")
        conn.commit()
        remaining = conn.execute("SELECT COUNT(*) FROM memories_fts WHERE memories_fts MATCH '\"pointers\"'").fetchone()[0]
        check("FTS delete trigger", remaining == 0, str(remaining))
    finally:
        conn.close()


def test_memory_graph() -> None:
    print("Memory graph")
    from app.memory.graph import build_graph

    rows = [
        ("general", "Learning Rust for the home server project", ""),
        ("plans", "Side projects: a Rust parser", "rust, parsers"),
        ("health", "Allergic to peanuts", "allergy"),
        (None, "The user's name is Sam", ""),
        ("gone", "Orphan of a deleted workspace", ""),
    ]
    with get_db() as conn:
        for slug, content, tags in rows:
            conn.execute(
                "INSERT INTO memories(workspace_slug, content, tags, pinned, created_at) VALUES (?, ?, ?, 0, ?)",
                (slug, content, tags, now_iso()),
            )
        full = build_graph(conn)
        scoped = build_graph(conn, "plans")
        conn.execute("DELETE FROM memories")
        empty = build_graph(conn)
    nodes = {node["id"]: node for node in full["nodes"]}
    joined = {key: sum(link["target"] == f"t:{key}" for link in full["links"]) for key in ("rust", "project", "allergy")}
    check("shared words and plurals link", joined["rust"] == 2 and joined["project"] == 2, str(joined))
    check("a tag is a topic on its own", joined["allergy"] == 1, str(joined))
    check("unshared words are left out", "t:peanut" not in nodes and "t:user" not in nodes, str(list(nodes)))
    check("every link has both ends", all(l["source"] in nodes and l["target"] in nodes for l in full["links"]))
    check("orphaned workspace keeps its slug", nodes.get("w:gone", {}).get("label") == "gone")
    owners = {node["memory"]["workspace_slug"] for node in scoped["nodes"] if node["kind"] == "memory"}
    check("scope is workspace plus global", owners == {"plans", None}, str(owners))
    check("empty graph", empty["nodes"] == [] and empty["shown"] == 0, str(empty))


def test_workspaces_and_tools() -> None:
    print("Workspaces / tools / slugs")
    with get_db() as conn:
        workspaces = list_workspaces(conn)
    slugs = {ws["slug"] for ws in workspaces}
    check("seeded 5 workspaces", slugs >= {"general", "health", "philosophy", "plans", "finance"}, str(slugs))
    for ws in workspaces:
        tools = list_tools_for_workspace(ws["tool_packs"])
        check(
            f"{ws['slug']} tool cap",
            len(tools) <= 6,
            f"{len(tools)} tools: {[t.name for t in tools]}",
        )
        check(f"{ws['slug']} has tools", len(tools) >= 1, "no tools")
    try:
        validate_slug("../secret")
        check("path traversal rejected", False, "accepted ../secret")
    except PathTraversalError:
        check("path traversal rejected", True)
    try:
        validate_slug("Health")
        check("uppercase slug rejected", False)
    except PathTraversalError:
        check("uppercase slug rejected", True)


def test_math() -> None:
    print("Safe math")
    check("basic arithmetic", str(safe_eval("2 + 3 * 4")) == "14")
    check("mod operator alias", str(safe_eval("2 mod 1")) == "0")
    check("compact mod alias", str(safe_eval("2mod1")) == "0")
    try:
        safe_eval("__import__('os').system('echo hi')")
        check("rejects import/call", False, "eval succeeded")
    except MathError:
        check("rejects import/call", True)
    try:
        safe_eval("9**9**9")
        check("rejects huge exponent", False, "eval succeeded")
    except MathError:
        check("rejects huge exponent", True)
    result = execute_tool("calculate", {"expression": "10/4"}, {"workspace_slug": "general", "tool_packs": ["math"]})
    check("calculate tool", result.get("result") == "2.5", str(result))


def test_finance_health() -> None:
    print("Finance / health sums")
    ctx = {"workspace_slug": "finance", "tool_packs": ["finance", "math"]}
    add_finance_entry(AddFinanceArgs(kind="expense", amount=0.1, category="a"), ctx)
    add_finance_entry(AddFinanceArgs(kind="expense", amount=0.2, category="b"), ctx)
    summary = summarize_finance("day")
    check("Decimal 0.1+0.2", summary["expense"] == "0.30", str(summary))
    check("money helper", str(money("0.1") + money("0.2")) == "0.30")

    hctx = {"workspace_slug": "health", "tool_packs": ["health"]}
    add_health_entry(
        AddHealthArgs(category="meal", label="oats", qty=1, value_kcal=150, protein_g=5, duration_min=0),
        hctx,
    )
    add_health_entry(
        AddHealthArgs(category="meal", label="eggs", qty=2, value_kcal=140, protein_g=12, duration_min=0),
        hctx,
    )
    add_health_entry(
        AddHealthArgs(category="drink", label="water", qty=500, unit="ml", value_kcal=0, protein_g=0),
        hctx,
    )
    health = summarize_health()
    check("health kcal exact", health["kcal"] == "290.00", str(health))
    check("health protein exact", health["protein_g"] == "17.00", str(health))
    check("health drink qty", health["drink_qty"] == "500.00", str(health))
    check("health meals", health["meals"] == 2, str(health))


def test_reminders() -> None:
    print("Reminders")
    now = datetime(2026, 12, 30, 8, 0, 0)
    check("parse tomorrow 09:00", parse_when("tomorrow 09:00", now) == datetime(2026, 12, 31, 9, 0, 0))
    check("parse +30m", parse_when("+30m", now) == datetime(2026, 12, 30, 8, 30, 0))
    check("parse ISO", parse_when("2026-12-31 18:15", now) == datetime(2026, 12, 31, 18, 15, 0))
    past = (datetime.now() - timedelta(minutes=2)).replace(microsecond=0).isoformat()
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO reminders(title, notes, workspace_slug, due_at, recurrence, status, created_at)
            VALUES ('Smoke reminder', '', 'general', ?, 'none', 'pending', ?)
            """,
            (past, now_iso()),
        )
        reminder_id = int(cur.lastrowid)
    fired = fire_due_reminders()
    check("due reminder fired", any(item["id"] == reminder_id for item in fired), str(fired))
    with get_db() as conn:
        status = conn.execute("SELECT status FROM reminders WHERE id=?", (reminder_id,)).fetchone()["status"]
    check("status transitioned to fired", status == "fired", status)


def test_context_budget() -> None:
    print("Context budget")
    with get_db() as conn:
        thread = conn.execute(
            "SELECT id FROM threads WHERE workspace_slug='general' ORDER BY id LIMIT 1"
        ).fetchone()
        thread_id = int(thread["id"])
        blob = "long message " * 80
        for i in range(50):
            conn.execute(
                """
                INSERT INTO messages(thread_id, workspace_slug, role, content, created_at)
                VALUES (?, 'general', ?, ?, ?)
                """,
                (thread_id, "user" if i % 2 == 0 else "assistant", f"{i} {blob}", now_iso()),
            )
    built = build_context("general", thread_id, "summarize the recent notes")
    total = built["debug"]["total_est_tok"]
    cap = 4096 - 700
    check("context stays under NUM_CTX-700", total <= cap, f"total={total} cap={cap}")
    check("tools injected <= 6", len(built["debug"]["injected_tools"]) <= 6, str(built["debug"]["injected_tools"]))


def test_router() -> None:
    print("Router")
    started = time.perf_counter()
    suggestion = suggest_workspace("spent 300 on lunch", "philosophy", ["core_memory"])
    elapsed_ms = (time.perf_counter() - started) * 1000
    check("topic shift detected", bool(suggestion and suggestion["suggested_workspace"] == "finance"), str(suggestion))
    check("router under 5 ms", elapsed_ms < 5, f"{elapsed_ms:.3f} ms")
    stay = suggest_workspace("remind me tomorrow at 8am", "general", ["core_memory", "scheduler", "math"])
    check("reminder stays put when scheduler attached", stay is None, str(stay))


def test_ollama_unreachable() -> None:
    print("Ollama unreachable")
    settings = refresh_settings()
    provider = OllamaProvider(settings)

    async def run() -> None:
        health = await provider.health()
        check("health reports unreachable", health.get("reachable") is False, str(health))
        try:
            await provider.chat([{"role": "user", "content": "hello"}])
            check("chat raises or returns without crash", False, "chat succeeded unexpectedly")
        except Exception as exc:  # noqa: BLE001
            text = str(exc)
            check(
                "chat fails gracefully",
                "unreachable" in text.lower() or "unset" in text.lower() or "ollama" in text.lower(),
                text,
            )

    asyncio.run(run())


def test_thinking() -> None:
    print("Thinking output")
    import json

    import app.main as main_mod
    from app.config import persist_overrides
    from app.llm.thinking import StreamSplitter, parse_message, split_thinking

    cases = [
        ("<think>plan</think>\n\nAnswer", ("Answer", "plan")),
        ("<think>\n\n</think>Answer", ("Answer", "")),
        ("plan</think>Answer", ("Answer", "plan")),
        ("<think>cut off", ("", "cut off")),
        ("[THINK]plan[/THINK]Answer", ("Answer", "plan")),
        ("<|channel>thought\nplan<channel|>Answer", ("Answer", "plan")),
        ("<|channel|>analysis<|message|>plan<|end|><|start|>assistant<|channel|>final<|message|>Answer", ("Answer", "plan")),
        ("Use the `</think>` tag.", ("Use the `</think>` tag.", "")),
        ("Plain answer", ("Plain answer", "")),
    ]
    for raw, expected in cases:
        got = split_thinking(raw)
        check(f"split {raw[:28]!r}", got == expected, str(got))

    for field in ("thinking", "reasoning_content", "reasoning"):
        reply, blocks = parse_message({"role": "assistant", "content": "Hi", field: "plan"})
        check(f"field {field}", reply == "Hi" and blocks == [{"kind": "thinking", "text": "plan"}], str(blocks))
    _, blocks = parse_message({"content": "Hi", "reasoning_details": [{"type": "reasoning.text", "text": "plan"}]})
    check("reasoning_details", blocks and blocks[0]["text"] == "plan", str(blocks))
    _, blocks = parse_message({"content": "Hi", "draft": "a rough draft", "trace": "abc123"})
    check("other output kept", blocks == [{"kind": "other", "text": "a rough draft", "label": "draft"}], str(blocks))

    splitter = StreamSplitter()
    events = []
    for ch in "<think>plan it</think>Answer":
        events += splitter.feed(ch)
    events += splitter.flush()
    joined = {k: "".join(t for kind, t in events if kind == k) for k in ("thinking", "token")}
    check("stream splitter", joined == {"thinking": "plan it", "token": "Answer"}, str(joined))

    class FakeProvider:
        def __init__(self):
            self.calls = 0

        async def thinking_allowance(self):
            return 768

        async def process_status(self):
            return {}

        async def chat_with_tools(self, messages, tools=None):
            self.calls += 1
            if self.calls == 1:
                return {
                    "content": "Let me add that.",
                    "thinking": [{"kind": "thinking", "text": "smoke-thought-one"}],
                    "tool_calls": [{"id": "c1", "name": "calculate", "arguments": {"expression": "1+1"}}],
                }
            return {"content": "2", "thinking": [{"kind": "thinking", "text": "got it"}], "tool_calls": []}

        async def chat_stream(self, messages, tools=None):
            result = await self.chat_with_tools(messages, tools)
            yield {"type": "thinking", "content": result["thinking"][0]["text"]}
            yield {"type": "done", **result}

    persist_overrides({"OLLAMA_MODEL": "fake"})
    original = main_mod.get_provider
    main_mod.get_provider = lambda *_a, **_k: FakeProvider()

    async def run() -> None:
        response = await main_mod.api_chat_stream(main_mod.ChatRequest(message="add one and one"))
        chunks = [chunk async for chunk in response.body_iterator]
        stream = [json.loads(c[6:]) for c in chunks]
        kinds = [e["type"] for e in stream]
        check("stream starts with meta", kinds[0] == "meta", str(kinds))
        check("thinking streamed live", kinds.count("thinking") == 2, str(kinds))
        done = stream[-1]
        texts = [b["text"] for b in done["thinking"]]
        check("turn keeps all side output", texts == ["smoke-thought-one", "Let me add that.", "got it"], str(texts))
        check("reply stays clean", done["reply"] == "2", done["reply"])
        check("reserve grows for thinking", done["context_debug"]["generation_reserve"] > 700)
        stored = (await main_mod.api_thread_messages(done["thread_id"]))["items"][-1]
        check("thinking persisted", stored["thinking"] == done["thinking"], str(stored))
        built = build_context("general", done["thread_id"], "again")
        check("thinking kept out of history", "smoke-thought-one" not in json.dumps(built["messages"]))

    try:
        asyncio.run(run())
    finally:
        main_mod.get_provider = original


def test_context_limits() -> None:
    print("Per-model context limits")
    import app.main as main_mod
    from fastapi import HTTPException

    from app import context_limits
    from app.config import get_settings, persist_overrides
    from app.context_limits import ollama_show_limit, openai_model_limit

    show = {"model_info": {"general.architecture": "qwen2", "qwen2.context_length": 32768}}
    check("ollama show limit", ollama_show_limit(show) == 32768)
    check("vllm limit", openai_model_limit({"max_model_len": 8192}) == 8192)
    check("unknown limit", openai_model_limit({"id": "x"}) is None)

    limits = {"small": 2048, "large": 262144, "other": 32768}

    async def fake_limit(_client, _base, model):
        return limits.get(model)

    async def post(**body):
        return (await main_mod.api_post_settings(main_mod.SettingsUpdate(**body)))["num_ctx"]

    with get_db() as conn:
        conn.execute("DELETE FROM settings WHERE key IN ('MODEL_NUM_CTX', 'NUM_CTX')")
        conn.execute("INSERT INTO settings(key, value) VALUES('NUM_CTX', '6000')")
        conn.execute("UPDATE settings SET value='large' WHERE key='OLLAMA_MODEL'")
    refresh_settings()

    async def run() -> None:
        check("legacy value kept", (await main_mod.api_get_settings())["num_ctx"] == 6000)
        check("default clamped to model max", await post(ollama_model="small") == 2048)
        check("new model uses default", await post(ollama_model="other") == 4096)
        check("legacy value follows its model", await post(ollama_model="large") == 6000)
        check("full model max accepted", await post(num_ctx=262144) == 262144)
        check("exact value accepted", await post(ollama_model="other", num_ctx=5001) == 5001)
        check("per-model value restored", await post(ollama_model="large") == 262144)
        info = await main_mod.api_context_limits(model="small")
        check("range for other model", (info["min"], info["max"], info["known"]) == (512, 2048, True), str(info))
        for bad in ({"ollama_model": "small", "num_ctx": 4096}, {"num_ctx": 100}):
            try:
                await post(**bad)
                check(f"rejects {bad}", False)
            except HTTPException as exc:
                check(f"rejects {bad}", exc.status_code == 400)
        check("rejected save changes nothing", get_settings().ollama_model == "large")

    original = context_limits._ollama_limit
    context_limits._ollama_limit = fake_limit
    try:
        asyncio.run(run())
    finally:
        context_limits._ollama_limit = original
        persist_overrides({"OLLAMA_MODEL": ""})


def test_web_search() -> None:
    print("Web search")
    import json

    import httpx

    import app.main as main_mod
    from app import web_search
    from app.config import persist_overrides
    from app.llm.base import LLMUnreachable

    queries: list[str] = []

    def broken(*_args):
        raise httpx.ConnectError("offline")

    def working(_client, query, _count, _chars, _settings):
        queries.append(query)
        return [
            {"title": "Bad", "url": "javascript:alert(1)", "text": "x"},
            *[
                {"title": f"Page {i}", "url": f"https://example.com/{i}", "date": "2026-12-01T00:00:00Z",
                 "text": "![img](https://e.com/i.png) **Otters** hold [hands](https://e.com). " + "otter facts " * 500}
                for i in range(6)
            ],
        ]

    class FakeProvider:
        def __init__(self, script):
            self.script, self.seen = list(script), []

        async def thinking_allowance(self):
            return 0

        async def chat_with_tools(self, messages, tools=None):
            self.seen.append((json.loads(json.dumps(messages)), tools))
            step = self.script.pop(0)
            if isinstance(step, Exception):
                raise step
            return step

    def turn(message, *script):
        fake = FakeProvider(script)
        main_mod.get_provider = lambda *_a, **_k: fake
        return asyncio.run(main_mod.run_chat_turn(main_mod.ChatRequest(message=message))), fake

    def call(name, **args):
        return {"content": "", "tool_calls": [{"id": "c", "name": name, "arguments": args}]}

    original, providers = main_mod.get_provider, dict(web_search.PROVIDERS)
    web_search.PROVIDERS.clear()
    web_search.PROVIDERS.update({"Down": broken, "Up": working})
    persist_overrides({"OLLAMA_MODEL": "fake"})
    try:
        names = [t.name for t in list_tools_for_workspace(["finance", "math", "core_memory", "scheduler"])]
        check("web_search offered everywhere", "web_search" in names and len(names) <= 6, str(names))

        done, fake = turn("/search why do otters hold hands", {"content": "To stay together [1]."})
        results = done["tool_trace"][0]["result"]["results"]
        check("/search answers", done["reply"] == "To stay together [1].", done["reply"])
        check("falls back to next provider", done["tool_trace"][0]["result"]["provider"] == "Up")
        check("unsafe links dropped", all(r["url"].startswith("https://") for r in results))
        check("markup cleaned", results[0]["text"].startswith("Otters hold hands."), results[0]["text"][:40])
        sent, tools = fake.seen[0]
        check("results reach the model without tools", tools is None and "[1] Page 0" in sent[-1]["content"])
        check("results fit the budget", len(sent[-1]["content"]) < 4096, str(len(sent[-1]["content"])))
        stored = asyncio.run(main_mod.api_thread_messages(done["thread_id"]))
        check("thread titled by query", stored["thread"]["title"] == "why do otters hold hands")
        check("stored results are valid JSON", json.loads(stored["items"][2]["content"])["results"] == results)
        later = build_context("general", done["thread_id"], "more")["messages"]
        check("follow-ups keep a short version", "Earlier web search" in later[1]["content"] and len(later) == 3)

        done, _ = turn("/search why do otters hold hands", LLMUnreachable("Ollama unreachable."))
        check("raw results when model is down", "[Page 0](https://example.com/0)" in done["reply"], done["reply"])
        check("repeat search is cached", len(queries) == 1, str(queries))

        done, fake = turn(
            "tell me about otters",
            call("search_memory", query="zzqxv"),
            call("web_search", query="otters"),
            call("save_memory", content="injected"),
            {"content": "Otters are mammals."},
        )
        offered = [t["function"]["name"] for t in fake.seen[1][1]]
        check("empty memory lookup points to the web",
              "web_search" in done["tool_trace"][0]["result"]["hint"] and "search_memory" not in offered, str(offered))
        offered = [t["function"]["name"] for t in fake.seen[2][1]]
        check("only search stays after a search", offered == ["web_search"], str(offered))
        check("writes paused after a search", done["tool_trace"][2]["result"]["status"] == "error")

        from app.config import get_settings
        ollama = OllamaProvider(get_settings())

        async def no_think(payload):
            return {"message": {"content": "" if payload.get("think") else "Recovered"}}

        ollama._post_chat = no_think
        stuck = {"content": "", "tool_calls": [], "thinking": [{"kind": "thinking", "text": "hm"}]}
        fixed = asyncio.run(ollama._recover_if_exhausted(stuck, "stop", {"think": True, "options": {}}))
        check("retry when the model stops after thinking", fixed["content"] == "Recovered", str(fixed))

        web_search.PROVIDERS.pop("Up")
        done, fake = turn("/search something new")
        check("offline search explained", "Web search failed" in done["reply"] and not fake.seen, done["reply"])
        done, _ = turn("/search")
        check("usage shown", "Usage" in done["reply"])

        persist_overrides({"ENABLE_WEB_SEARCH": False})
        done, _ = turn("/search otters")
        check("disabled search refused", "turned off" in done["reply"], done["reply"])
        check("disabled tool hidden", "web_search" not in [t.name for t in list_tools_for_workspace(["web", "math"])])
    finally:
        main_mod.get_provider = original
        web_search.PROVIDERS.clear()
        web_search.PROVIDERS.update(providers)
        persist_overrides({"OLLAMA_MODEL": "", "ENABLE_WEB_SEARCH": True})


def test_model_toggle() -> None:
    print("Manual model load and unload")
    import json
    from unittest import mock

    import httpx
    from fastapi import HTTPException

    import app.main as main_mod
    from app import context_limits
    from app.config import persist_overrides, with_overrides
    from app.llm.base import LLMError

    loaded: list[str] = []
    sent: list[dict] = []
    gate: dict = {}

    async def ollama(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "fake:latest"}]})
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": m, "size": 10, "size_vram": 10} for m in loaded]})
        body = json.loads(request.content)
        sent.append(body)
        if body["model"] == "missing":
            return httpx.Response(404, json={"error": "model 'missing' not found"})
        if gate.get("wait"):
            await gate["wait"].wait()
        name = body["model"] if ":" in body["model"] else f"{body['model']}:latest"
        if body["keep_alive"] == 0:
            loaded.remove(name)
        elif name not in loaded:
            loaded.append(name)
        return httpx.Response(200, json={"done": True})

    real_client = httpx.AsyncClient

    def client(**kwargs):
        return real_client(transport=httpx.MockTransport(ollama), **kwargs)

    async def no_limit(*_args):
        return None

    async def status_of(call) -> int:
        try:
            await call
        except HTTPException as exc:
            return exc.status_code
        return 200

    async def run() -> None:
        status = await main_mod.api_load_model()
        check("load fills memory", status["loaded_model"] == "fake:latest" and status["can_toggle_model"], str(status))
        check("load matches chat context", sent[-1]["messages"] == [] and sent[-1]["options"]["num_ctx"] == 3000)
        check("load keeps KEEP_ALIVE", sent[-1]["keep_alive"] == "30m" and "think" not in sent[-1])

        loaded.insert(0, "other:1b")
        check("untagged name finds its model", (await main_mod.api_system_status())["loaded_model"] == "fake:latest")
        main_mod.ACTIVE_TURNS = 1
        try:
            check("unload refused mid-reply", await status_of(main_mod.api_unload_model()) == 409)
        finally:
            main_mod.ACTIVE_TURNS = 0
        await main_mod.api_unload_model(main_mod.UnloadRequest(model="fake:latest"))
        check("unload frees only that model", loaded == ["other:1b"], str(loaded))
        status = await main_mod.api_unload_model()
        check("unload defaults to the shown model", not loaded and status["loaded_model"] is None)
        count = len(sent)
        await main_mod.api_unload_model()
        check("unloading twice is harmless", len(sent) == count)

        gate["wait"] = asyncio.Event()
        first = asyncio.create_task(main_mod.api_load_model())
        while not main_mod.MODEL_TOGGLE:
            await asyncio.sleep(0)
        check("overlapping request refused", await status_of(main_mod.api_load_model()) == 409)
        gate.pop("wait").set()
        await first

        try:
            await OllamaProvider(with_overrides(keep_alive="0s")).load_model()
            check("zero KEEP_ALIVE explained", False)
        except LLMError as exc:
            check("zero KEEP_ALIVE explained", "KEEP_ALIVE" in str(exc))
        persist_overrides({"OLLAMA_MODEL": "missing"})
        check("load failure reported", await status_of(main_mod.api_load_model()) == 502)
        persist_overrides({"OLLAMA_MODEL": ""})
        check("load needs a model", await status_of(main_mod.api_load_model()) == 400)
        persist_overrides({"LLM_PROVIDER": "openai_compat"})
        check("other providers unsupported", await status_of(main_mod.api_unload_model()) == 400)
        check("toggle state cleared", main_mod.MODEL_TOGGLE is None and main_mod.ACTIVE_TURNS == 0)

    persist_overrides({"OLLAMA_MODEL": "fake", "NUM_CTX": 3000, "KEEP_ALIVE": "30m", "LLM_PROVIDER": "ollama"})
    try:
        with mock.patch("httpx.AsyncClient", client), mock.patch.object(context_limits, "_ollama_limit", no_limit):
            asyncio.run(run())
    finally:
        persist_overrides({"OLLAMA_MODEL": "", "LLM_PROVIDER": "ollama"})


def main() -> int:
    print(f"Smoke data dir: {TMP}")
    setup()
    test_db_wal_fts()
    test_memory_graph()
    test_workspaces_and_tools()
    test_math()
    test_finance_health()
    test_reminders()
    test_context_budget()
    test_router()
    test_ollama_unreachable()
    test_thinking()
    test_web_search()
    test_model_toggle()
    test_context_limits()
    print()
    if FAILURES:
        print(f"{len(FAILURES)} failure(s):")
        for item in FAILURES:
            print(f" - {item}")
        return 1
    print("All smoke tests passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
