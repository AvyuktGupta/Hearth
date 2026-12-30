"""SQLite (WAL) schema, FTS5, and workspace seeding."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from app.config import data_dir, db_path, memory_dir

WORKSPACE_SEEDS: list[dict[str, Any]] = [
    {
        "slug": "general",
        "name": "General",
        "description": "Everyday assistant chat and a cross-workspace overview.",
        "system_prompt": (
            "You are the General workspace assistant. Help with everyday questions, "
            "quick lookups in memory, reminders, and light math. Keep answers short."
        ),
        "tool_packs": ["core_memory", "scheduler", "math"],
        "color": "#ff5314",
        "sort_order": 1,
    },
    {
        "slug": "health",
        "name": "Health",
        "description": "Meals, hydration, activity, sleep, and habit logs.",
        "system_prompt": (
            "You are the Health workspace assistant. Log meals, drinks, activity, sleep, "
            "and metrics only through tools. Never invent calorie, protein, or duration totals."
        ),
        "tool_packs": ["health", "core_memory", "scheduler"],
        "color": "#1fdb5f",
        "sort_order": 2,
    },
    {
        "slug": "philosophy",
        "name": "Philosophy",
        "description": "Reflective discussion, reading notes, ideas, and concepts.",
        "system_prompt": (
            "You are the Philosophy workspace assistant. Discuss ideas carefully, keep "
            "reading notes, and save durable insights to memory when asked."
        ),
        "tool_packs": ["core_memory"],
        "color": "#c43dff",
        "sort_order": 3,
    },
    {
        "slug": "plans",
        "name": "Plans & Ideas",
        "description": "Future goals, milestones, and a brainstorming inbox.",
        "system_prompt": (
            "You are the Plans & Ideas workspace assistant. Capture ideas, track goals, "
            "and set reminders. Use tools for dates and math; do not invent deadlines."
        ),
        "tool_packs": ["core_memory", "scheduler", "math"],
        "color": "#ffab00",
        "sort_order": 4,
    },
    {
        "slug": "finance",
        "name": "Finance",
        "description": "Income, expenses, budgets, and savings math.",
        "system_prompt": (
            "You are the Finance workspace assistant. Record income and expenses through "
            "tools. Never add amounts yourself; quote tool totals exactly."
        ),
        "tool_packs": ["finance", "math", "core_memory", "scheduler"],
        "color": "#1f9dff",
        "sort_order": 5,
    },
]


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def today_str() -> str:
    return datetime.now().date().isoformat()


def connect(path: Path | None = None) -> sqlite3.Connection:
    target = path or db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


@contextmanager
def get_db(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {k: row[k] for k in row.keys()}


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [{k: row[k] for k in row.keys()} for row in rows]


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS workspaces (
    slug TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    system_prompt TEXT NOT NULL,
    tool_packs_json TEXT NOT NULL,
    color TEXT,
    sort_order INTEGER,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS threads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_slug TEXT REFERENCES workspaces(slug) ON DELETE CASCADE,
    title TEXT NOT NULL,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id INTEGER REFERENCES threads(id) ON DELETE CASCADE,
    workspace_slug TEXT,
    role TEXT,
    content TEXT,
    tool_calls_json TEXT,
    tool_name TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_slug TEXT,
    content TEXT NOT NULL,
    tags TEXT,
    pinned INTEGER DEFAULT 0,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS ideas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_slug TEXT,
    title TEXT NOT NULL,
    details TEXT,
    status TEXT DEFAULT 'inbox',
    target_date TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    notes TEXT,
    workspace_slug TEXT,
    due_at TEXT NOT NULL,
    recurrence TEXT DEFAULT 'none',
    status TEXT DEFAULT 'pending',
    notified_at TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS health_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    day TEXT NOT NULL,
    category TEXT NOT NULL,
    label TEXT NOT NULL,
    qty REAL DEFAULT 1,
    unit TEXT,
    value_kcal REAL DEFAULT 0,
    protein_g REAL DEFAULT 0,
    duration_min REAL DEFAULT 0,
    meta_json TEXT
);

CREATE TABLE IF NOT EXISTS finance_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    day TEXT NOT NULL,
    kind TEXT NOT NULL,
    amount REAL NOT NULL,
    currency TEXT DEFAULT 'INR',
    category TEXT,
    note TEXT
);

CREATE TABLE IF NOT EXISTS tool_audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    thread_id INTEGER,
    workspace_slug TEXT,
    tool_name TEXT,
    args_json TEXT,
    result_json TEXT,
    success INTEGER,
    latency_ms INTEGER
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE INDEX IF NOT EXISTS idx_threads_workspace ON threads(workspace_slug, updated_at);
CREATE INDEX IF NOT EXISTS idx_messages_thread ON messages(thread_id, id);
CREATE INDEX IF NOT EXISTS idx_memories_workspace ON memories(workspace_slug, pinned);
CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(status, due_at);
CREATE INDEX IF NOT EXISTS idx_health_day ON health_logs(day, category);
CREATE INDEX IF NOT EXISTS idx_finance_day ON finance_logs(day, kind);
CREATE INDEX IF NOT EXISTS idx_ideas_workspace ON ideas(workspace_slug, status);
"""

FTS_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    content,
    tags,
    workspace_slug,
    content='memories',
    content_rowid='id',
    tokenize='porter unicode61'
);

CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, content, tags, workspace_slug)
    VALUES (new.id, new.content, new.tags, new.workspace_slug);
END;

CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content, tags, workspace_slug)
    VALUES ('delete', old.id, old.content, old.tags, old.workspace_slug);
END;

CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content, tags, workspace_slug)
    VALUES ('delete', old.id, old.content, old.tags, old.workspace_slug);
    INSERT INTO memories_fts(rowid, content, tags, workspace_slug)
    VALUES (new.id, new.content, new.tags, new.workspace_slug);
END;
"""


def init_db(path: Path | None = None) -> None:
    data_dir().mkdir(parents=True, exist_ok=True)
    memory_dir().mkdir(parents=True, exist_ok=True)
    (memory_dir() / "workspaces").mkdir(parents=True, exist_ok=True)
    (memory_dir() / "daily").mkdir(parents=True, exist_ok=True)

    with get_db(path) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.executescript(FTS_SQL)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(messages)")}
        if "thinking_json" not in columns:
            conn.execute("ALTER TABLE messages ADD COLUMN thinking_json TEXT")
        _seed_workspaces(conn)
        _ensure_default_threads(conn)


def _seed_workspaces(conn: sqlite3.Connection) -> None:
    created = now_iso()
    for seed in WORKSPACE_SEEDS:
        existing = conn.execute(
            "SELECT slug FROM workspaces WHERE slug=?", (seed["slug"],)
        ).fetchone()
        if existing:
            continue
        conn.execute(
            """
            INSERT INTO workspaces(
                slug, name, description, system_prompt, tool_packs_json,
                color, sort_order, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                seed["slug"],
                seed["name"],
                seed["description"],
                seed["system_prompt"],
                json.dumps(seed["tool_packs"]),
                seed["color"],
                seed["sort_order"],
                created,
            ),
        )


def _ensure_default_threads(conn: sqlite3.Connection) -> None:
    created = now_iso()
    workspaces = conn.execute("SELECT slug, name FROM workspaces").fetchall()
    for ws in workspaces:
        count = conn.execute(
            "SELECT COUNT(*) AS n FROM threads WHERE workspace_slug=?",
            (ws["slug"],),
        ).fetchone()["n"]
        if count == 0:
            conn.execute(
                """
                INSERT INTO threads(workspace_slug, title, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (ws["slug"], f"{ws['name']} chat", created, created),
            )


def get_workspace(conn: sqlite3.Connection, slug: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM workspaces WHERE slug=?", (slug,)).fetchone()
    data = row_to_dict(row)
    if data:
        data["tool_packs"] = json.loads(data["tool_packs_json"] or "[]")
    return data


def list_workspaces(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM workspaces ORDER BY sort_order ASC, name ASC"
    ).fetchall()
    out = []
    for row in rows:
        item = row_to_dict(row) or {}
        item["tool_packs"] = json.loads(item.get("tool_packs_json") or "[]")
        out.append(item)
    return out
