"""Lightweight asyncio reminder loop. 30s tick, zero LLM calls."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from app.db import get_db, now_iso, rows_to_dicts
from app.notifier import notifier
from app.tools.scheduler_tools import advance_recurrence

TICK_SECONDS = 30


def due_reminders(now: datetime | None = None) -> list[dict[str, Any]]:
    stamp = (now or datetime.now()).replace(microsecond=0).isoformat()
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, title, notes, workspace_slug, due_at, recurrence, status
            FROM reminders
            WHERE status IN ('pending', 'snoozed') AND due_at <= ?
            ORDER BY due_at ASC
            """,
            (stamp,),
        ).fetchall()
    return rows_to_dicts(rows)


def fire_due_reminders(now: datetime | None = None) -> list[dict[str, Any]]:
    fired: list[dict[str, Any]] = []
    stamp = now_iso()
    for item in due_reminders(now):
        recurrence = item.get("recurrence") or "none"
        with get_db() as conn:
            if recurrence in {"daily", "weekly", "monthly"}:
                next_due = advance_recurrence(item["due_at"], recurrence)
                conn.execute(
                    """
                    UPDATE reminders
                    SET due_at=?, notified_at=?, status='pending'
                    WHERE id=?
                    """,
                    (next_due, stamp, item["id"]),
                )
                item["next_due_at"] = next_due
                item["status"] = "pending"
            else:
                conn.execute(
                    """
                    UPDATE reminders
                    SET status='fired', notified_at=?
                    WHERE id=?
                    """,
                    (stamp, item["id"]),
                )
                item["status"] = "fired"
        fired.append(item)
    return fired


async def reminder_loop(stop_event: asyncio.Event | None = None) -> None:
    while True:
        if stop_event and stop_event.is_set():
            return
        try:
            fired = fire_due_reminders()
            for item in fired:
                await notifier.publish(
                    {
                        "type": "reminder",
                        "id": item["id"],
                        "title": item["title"],
                        "body": item.get("notes") or item["title"],
                        "due_at": item["due_at"],
                        "workspace_slug": item.get("workspace_slug"),
                        "status": item.get("status"),
                    }
                )
        except Exception:
            pass
        try:
            if stop_event:
                await asyncio.wait_for(stop_event.wait(), timeout=TICK_SECONDS)
                return
            await asyncio.sleep(TICK_SECONDS)
        except asyncio.TimeoutError:
            continue
