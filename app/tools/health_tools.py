"""Health logs with exact Python sums for daily summaries."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.db import get_db, now_iso, today_str
from app.tools.registry import tool

TWOPLACES = Decimal("0.01")


def qty_dec(value: Any) -> Decimal:
    return Decimal(str(value or 0)).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


class AddHealthArgs(BaseModel):
    category: Literal["meal", "drink", "activity", "sleep", "metric", "note"]
    label: str = Field(..., min_length=1, max_length=120)
    qty: float = Field(default=1, ge=0)
    unit: str = Field(default="", max_length=24)
    value_kcal: float = Field(default=0, ge=0)
    protein_g: float = Field(default=0, ge=0)
    duration_min: float = Field(default=0, ge=0)


class HealthSummaryArgs(BaseModel):
    day: str | None = Field(default=None, max_length=10)


class ListHealthArgs(BaseModel):
    day: str | None = Field(default=None, max_length=10)
    limit: int = Field(default=20, ge=1, le=50)


def summarize_health(day: str | None = None) -> dict[str, Any]:
    target = day or today_str()
    totals = {
        "kcal": Decimal("0.00"),
        "protein_g": Decimal("0.00"),
        "duration_min": Decimal("0.00"),
        "drink_qty": Decimal("0.00"),
        "meals": 0,
        "entries": 0,
    }
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT category, qty, value_kcal, protein_g, duration_min
            FROM health_logs WHERE day=?
            """,
            (target,),
        ).fetchall()
    for row in rows:
        totals["entries"] += 1
        totals["kcal"] += qty_dec(row["value_kcal"])
        totals["protein_g"] += qty_dec(row["protein_g"])
        totals["duration_min"] += qty_dec(row["duration_min"])
        if row["category"] == "meal":
            totals["meals"] += 1
        if row["category"] == "drink":
            totals["drink_qty"] += qty_dec(row["qty"])
    return {
        "status": "ok",
        "day": target,
        "entries": totals["entries"],
        "meals": totals["meals"],
        "kcal": f"{totals['kcal']:.2f}",
        "protein_g": f"{totals['protein_g']:.2f}",
        "duration_min": f"{totals['duration_min']:.2f}",
        "drink_qty": f"{totals['drink_qty']:.2f}",
    }


@tool(
    name="add_health_entry",
    description="Log a meal, drink, activity, sleep, metric, or health note.",
    pack="health",
    args_model=AddHealthArgs,
    priority=10,
)
def add_health_entry(args: AddHealthArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    ts = now_iso()
    day = today_str()
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO health_logs(
                ts, day, category, label, qty, unit, value_kcal, protein_g, duration_min, meta_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ts,
                day,
                args.category,
                args.label.strip(),
                float(qty_dec(args.qty)),
                args.unit.strip(),
                float(qty_dec(args.value_kcal)),
                float(qty_dec(args.protein_g)),
                float(qty_dec(args.duration_min)),
                None,
            ),
        )
        entry_id = int(cur.lastrowid)
    return {
        "status": "ok",
        "id": entry_id,
        "day": day,
        "category": args.category,
        "label": args.label.strip(),
    }


@tool(
    name="get_health_summary",
    description="Return exact health totals for a day (YYYY-MM-DD). Defaults to today.",
    pack="health",
    args_model=HealthSummaryArgs,
    priority=20,
)
def get_health_summary(args: HealthSummaryArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    return summarize_health(args.day)


@tool(
    name="list_health_entries",
    description="List health log entries for a day. Defaults to today.",
    pack="health",
    args_model=ListHealthArgs,
    priority=30,
)
def list_health_entries(args: ListHealthArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    target = args.day or today_str()
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, ts, day, category, label, qty, unit, value_kcal, protein_g, duration_min
            FROM health_logs WHERE day=?
            ORDER BY id DESC LIMIT ?
            """,
            (target, args.limit),
        ).fetchall()
    items = []
    for row in rows:
        item = {k: row[k] for k in row.keys()}
        item["qty"] = f"{qty_dec(item['qty']):.2f}"
        item["value_kcal"] = f"{qty_dec(item['value_kcal']):.2f}"
        item["protein_g"] = f"{qty_dec(item['protein_g']):.2f}"
        item["duration_min"] = f"{qty_dec(item['duration_min']):.2f}"
        items.append(item)
    return {"status": "ok", "day": target, "items": items}
