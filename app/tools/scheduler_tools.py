"""Reminder tools. Timestamps are parsed and stored by Python, never by the LLM."""

from __future__ import annotations

import calendar
import re
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.db import get_db, now_iso
from app.tools.registry import tool

ISO_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$"
)
TODAY_RE = re.compile(r"^today(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$", re.I)
TOMORROW_RE = re.compile(r"^tomorrow(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$", re.I)
REL_RE = re.compile(r"^\+(\d+)\s*([mhd])$", re.I)
TIME_ONLY_RE = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")


class ReminderParseError(ValueError):
    pass


def parse_when(when: str, now: datetime | None = None) -> datetime:
    now = now or datetime.now().replace(microsecond=0)
    text = (when or "").strip()
    if not text:
        raise ReminderParseError("missing time")

    rel = REL_RE.fullmatch(text)
    if rel:
        amount = int(rel.group(1))
        unit = rel.group(2).lower()
        delta = {"m": timedelta(minutes=amount), "h": timedelta(hours=amount), "d": timedelta(days=amount)}[unit]
        return now + delta

    iso = ISO_RE.fullmatch(text)
    if iso:
        day = iso.group(1)
        hour = int(iso.group(2) or 9)
        minute = int(iso.group(3) or 0)
        second = int(iso.group(4) or 0)
        try:
            return datetime.fromisoformat(f"{day}T{hour:02d}:{minute:02d}:{second:02d}")
        except ValueError as exc:
            raise ReminderParseError("invalid ISO timestamp") from exc

    today = TODAY_RE.fullmatch(text)
    if today:
        hour = int(today.group(1) or 9)
        minute = int(today.group(2) or 0)
        second = int(today.group(3) or 0)
        return now.replace(hour=hour, minute=minute, second=second, microsecond=0)

    tomorrow = TOMORROW_RE.fullmatch(text)
    if tomorrow:
        hour = int(tomorrow.group(1) or 9)
        minute = int(tomorrow.group(2) or 0)
        second = int(tomorrow.group(3) or 0)
        target = (now + timedelta(days=1)).replace(
            hour=hour, minute=minute, second=second, microsecond=0
        )
        return target

    time_only = TIME_ONLY_RE.fullmatch(text)
    if time_only:
        hour = int(time_only.group(1))
        minute = int(time_only.group(2))
        second = int(time_only.group(3) or 0)
        candidate = now.replace(hour=hour, minute=minute, second=second, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        return candidate

    raise ReminderParseError(
        "use YYYY-MM-DD HH:MM, today HH:MM, tomorrow HH:MM, +30m, +2h, or +3d"
    )


def to_iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def advance_recurrence(due_at: str, recurrence: str) -> str:
    current = datetime.fromisoformat(due_at)
    if recurrence == "daily":
        nxt = current + timedelta(days=1)
    elif recurrence == "weekly":
        nxt = current + timedelta(days=7)
    elif recurrence == "monthly":
        month = current.month + 1
        year = current.year + (1 if month > 12 else 0)
        month = 1 if month > 12 else month
        last = calendar.monthrange(year, month)[1]
        nxt = current.replace(year=year, month=month, day=min(current.day, last))
    else:
        nxt = current
    return to_iso(nxt)


class CreateReminderArgs(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    when: str = Field(..., min_length=1, max_length=64)
    notes: str = Field(default="", max_length=1000)
    recurrence: Literal["none", "daily", "weekly", "monthly"] = "none"


class ListRemindersArgs(BaseModel):
    status: Literal["pending", "fired", "snoozed", "done", "all"] = "pending"
    limit: int = Field(default=10, ge=1, le=30)


class ReminderIdArgs(BaseModel):
    reminder_id: int = Field(..., ge=1)


class SnoozeReminderArgs(BaseModel):
    reminder_id: int = Field(..., ge=1)
    duration: Literal["+15m", "+1h", "+1d"] = "+15m"


@tool(
    name="create_reminder",
    description="Create a reminder. Pass when as YYYY-MM-DD HH:MM, today HH:MM, tomorrow HH:MM, +30m, +2h, or +3d.",
    pack="scheduler",
    args_model=CreateReminderArgs,
    priority=10,
)
def create_reminder(args: CreateReminderArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    try:
        due = parse_when(args.when)
    except ReminderParseError as exc:
        return {"status": "error", "error": str(exc)}
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO reminders(title, notes, workspace_slug, due_at, recurrence, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (
                args.title.strip(),
                args.notes.strip(),
                ctx.get("workspace_slug"),
                to_iso(due),
                args.recurrence,
                now_iso(),
            ),
        )
        reminder_id = int(cur.lastrowid)
    return {
        "status": "ok",
        "id": reminder_id,
        "title": args.title.strip(),
        "due_at": to_iso(due),
        "recurrence": args.recurrence,
    }


@tool(
    name="list_reminders",
    description="List reminders. Default status is pending.",
    pack="scheduler",
    args_model=ListRemindersArgs,
    priority=20,
)
def list_reminders(args: ListRemindersArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    with get_db() as conn:
        if args.status == "all":
            rows = conn.execute(
                """
                SELECT id, title, notes, workspace_slug, due_at, recurrence, status
                FROM reminders ORDER BY due_at ASC LIMIT ?
                """,
                (args.limit,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, title, notes, workspace_slug, due_at, recurrence, status
                FROM reminders WHERE status=? ORDER BY due_at ASC LIMIT ?
                """,
                (args.status, args.limit),
            ).fetchall()
    return {"status": "ok", "items": [{k: row[k] for k in row.keys()} for row in rows]}


@tool(
    name="complete_reminder",
    description="Mark a reminder as done.",
    pack="scheduler",
    args_model=ReminderIdArgs,
    priority=30,
)
def complete_reminder(args: ReminderIdArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    with get_db() as conn:
        cur = conn.execute(
            "UPDATE reminders SET status='done' WHERE id=?",
            (args.reminder_id,),
        )
        if cur.rowcount == 0:
            return {"status": "error", "error": "reminder not found"}
    return {"status": "ok", "id": args.reminder_id, "reminder_status": "done"}


@tool(
    name="snooze_reminder",
    description="Snooze a reminder by +15m, +1h, or +1d.",
    pack="scheduler",
    args_model=SnoozeReminderArgs,
    priority=40,
)
def snooze_reminder(args: SnoozeReminderArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    due = parse_when(args.duration)
    with get_db() as conn:
        cur = conn.execute(
            """
            UPDATE reminders
            SET status='snoozed', due_at=?, notified_at=NULL
            WHERE id=?
            """,
            (to_iso(due), args.reminder_id),
        )
        if cur.rowcount == 0:
            return {"status": "error", "error": "reminder not found"}
        conn.execute(
            "UPDATE reminders SET status='pending' WHERE id=?",
            (args.reminder_id,),
        )
    return {"status": "ok", "id": args.reminder_id, "due_at": to_iso(due), "reminder_status": "pending"}
