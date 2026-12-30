"""SQLite FTS5 BM25 keyword search with workspace weighting."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

FTS_SPECIAL = re.compile(r'[-*"():^~]')
TOKEN_RE = re.compile(r"[A-Za-z0-9_]+", re.UNICODE)


def sanitize_fts_query(query: str) -> str:
    """Turn arbitrary user text into a safe FTS5 MATCH string.

    Special operators such as -, *, quotes, colons, and parentheses are stripped
    so natural-language prompts never raise sqlite3.OperationalError.
    """
    if not query:
        return ""
    cleaned = FTS_SPECIAL.sub(" ", query)
    tokens = TOKEN_RE.findall(cleaned)
    safe: list[str] = []
    for token in tokens:
        token = token.strip("_")
        if len(token) < 2:
            continue
        safe.append(f'"{token}"')
        if len(safe) >= 12:
            break
    # OR keeps natural-language prompts useful: extra tokens should not
    # eliminate a hit that matches the distinctive words.
    return " OR ".join(safe)


def search_memories(
    conn: sqlite3.Connection,
    query: str,
    workspace: str | None = None,
    limit: int = 8,
) -> list[dict[str, Any]]:
    match = sanitize_fts_query(query)
    if not match:
        return _fallback_recent(conn, workspace, limit)

    try:
        rows = conn.execute(
            """
            SELECT m.id, m.workspace_slug, m.content, m.tags, m.pinned, m.created_at,
                   bm25(memories_fts) AS rank
            FROM memories_fts
            JOIN memories m ON m.id = memories_fts.rowid
            WHERE memories_fts MATCH ?
            ORDER BY rank
            LIMIT 40
            """,
            (match,),
        ).fetchall()
    except sqlite3.OperationalError:
        return _fallback_recent(conn, workspace, limit)

    scored: list[tuple[float, dict[str, Any]]] = []
    seen: set[int] = set()
    for row in rows:
        item = {k: row[k] for k in row.keys()}
        mem_id = int(item["id"])
        if mem_id in seen:
            continue
        seen.add(mem_id)
        rank = float(item.get("rank") or 0.0)
        boost = 0.0
        slug = item.get("workspace_slug")
        if workspace and slug == workspace:
            boost -= 4.0
        elif not slug:
            boost -= 1.5
        if item.get("pinned"):
            boost -= 1.0
        scored.append((rank + boost, item))

    scored.sort(key=lambda pair: pair[0])
    results = []
    for _, item in scored[: max(1, min(limit, 20))]:
        item.pop("rank", None)
        results.append(item)
    return results


def _fallback_recent(
    conn: sqlite3.Connection, workspace: str | None, limit: int
) -> list[dict[str, Any]]:
    if workspace:
        rows = conn.execute(
            """
            SELECT id, workspace_slug, content, tags, pinned, created_at
            FROM memories
            WHERE workspace_slug=? OR workspace_slug IS NULL
            ORDER BY pinned DESC, id DESC
            LIMIT ?
            """,
            (workspace, max(1, min(limit, 20))),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, workspace_slug, content, tags, pinned, created_at
            FROM memories
            ORDER BY pinned DESC, id DESC
            LIMIT ?
            """,
            (max(1, min(limit, 20)),),
        ).fetchall()
    return [{k: row[k] for k in row.keys()} for row in rows]


def list_pinned(
    conn: sqlite3.Connection, workspace: str | None = None, limit: int = 10
) -> list[dict[str, Any]]:
    if workspace:
        rows = conn.execute(
            """
            SELECT id, workspace_slug, content, tags, pinned, created_at
            FROM memories
            WHERE pinned=1 AND (workspace_slug=? OR workspace_slug IS NULL)
            ORDER BY id DESC
            LIMIT ?
            """,
            (workspace, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT id, workspace_slug, content, tags, pinned, created_at
            FROM memories
            WHERE pinned=1
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [{k: row[k] for k in row.keys()} for row in rows]
