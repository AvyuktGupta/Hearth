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


def main() -> int:
    print(f"Smoke data dir: {TMP}")
    setup()
    test_db_wal_fts()
    test_workspaces_and_tools()
    test_math()
    test_finance_health()
    test_reminders()
    test_context_budget()
    test_router()
    test_ollama_unreachable()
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
