"""Memory and idea tools backed by SQLite + markdown daily notes."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.config import get_settings
from app.db import get_db, now_iso
from app.memory.fts_store import list_pinned, search_memories
from app.memory.markdown_store import append_daily
from app.memory.semantic_stub import get_semantic_index
from app.tools.registry import tool


class SaveMemoryArgs(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000)
    tags: str = Field(default="", max_length=200)
    pinned: bool = False
    global_memory: bool = False


class SearchMemoryArgs(BaseModel):
    query: str = Field(..., min_length=1, max_length=300)
    limit: int = Field(default=5, ge=1, le=10)


class ListPinnedArgs(BaseModel):
    limit: int = Field(default=8, ge=1, le=20)


class SaveIdeaArgs(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    details: str = Field(default="", max_length=2000)
    target_date: str | None = Field(default=None, max_length=32)


class ListIdeasArgs(BaseModel):
    status: Literal["inbox", "active", "archived", "all"] = "inbox"
    limit: int = Field(default=10, ge=1, le=30)


@tool(
    name="save_memory",
    description="Save a durable fact or note to the current workspace memory.",
    pack="core_memory",
    args_model=SaveMemoryArgs,
    priority=10,
)
def save_memory(args: SaveMemoryArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    workspace = None if args.global_memory else ctx.get("workspace_slug")
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO memories(workspace_slug, content, tags, pinned, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (workspace, args.content.strip(), args.tags.strip(), int(args.pinned), now_iso()),
        )
        memory_id = int(cur.lastrowid)
    get_semantic_index().index(memory_id, args.content, workspace)
    append_daily("memory", workspace, args.content.strip())
    return {"status": "ok", "id": memory_id, "workspace_slug": workspace}


@tool(
    name="search_memory",
    description="Search only the personal notes the user saved earlier. Contains no general knowledge.",
    pack="core_memory",
    args_model=SearchMemoryArgs,
    priority=20,
)
def search_memory(args: SearchMemoryArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    with get_db() as conn:
        hits = search_memories(
            conn, args.query, workspace=ctx.get("workspace_slug"), limit=args.limit
        )
    semantic = get_semantic_index().search(
        args.query, ctx.get("workspace_slug"), limit=args.limit
    )
    result: dict[str, Any] = {"status": "ok", "hits": hits, "semantic_hits": semantic}
    if not hits and not semantic and get_settings().enable_web_search:
        result["hint"] = (
            "Nothing saved. If this is a question about the world (history, facts, quotes, people), "
            "call web_search now. Do not guess."
        )
    return result


@tool(
    name="save_idea",
    description="Add an idea to the current workspace inbox.",
    pack="core_memory",
    args_model=SaveIdeaArgs,
    priority=30,
)
def save_idea(args: SaveIdeaArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    workspace = ctx.get("workspace_slug")
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO ideas(workspace_slug, title, details, status, target_date, created_at)
            VALUES (?, ?, ?, 'inbox', ?, ?)
            """,
            (workspace, args.title.strip(), args.details.strip(), args.target_date, now_iso()),
        )
        idea_id = int(cur.lastrowid)
    append_daily("idea", workspace, args.title.strip())
    return {"status": "ok", "id": idea_id, "title": args.title.strip()}


@tool(
    name="list_pinned_memories",
    description="List pinned memories for the current workspace and global pins.",
    pack="core_memory",
    args_model=ListPinnedArgs,
    priority=40,
)
def list_pinned_memories(args: ListPinnedArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    with get_db() as conn:
        items = list_pinned(conn, ctx.get("workspace_slug"), limit=args.limit)
    return {"status": "ok", "items": items}


@tool(
    name="list_ideas",
    description="List ideas in the current workspace inbox or another status.",
    pack="core_memory",
    args_model=ListIdeasArgs,
    priority=50,
)
def list_ideas(args: ListIdeasArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    workspace = ctx.get("workspace_slug")
    with get_db() as conn:
        if args.status == "all":
            rows = conn.execute(
                """
                SELECT id, title, details, status, target_date, created_at
                FROM ideas WHERE workspace_slug=?
                ORDER BY id DESC LIMIT ?
                """,
                (workspace, args.limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, title, details, status, target_date, created_at
                FROM ideas WHERE workspace_slug=? AND status=?
                ORDER BY id DESC LIMIT ?
                """,
                (workspace, args.status, args.limit),
            ).fetchall()
    items = [{k: row[k] for k in row.keys()} for row in rows]
    return {"status": "ok", "items": items}
