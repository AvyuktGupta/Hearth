"""Finance logs with Decimal aggregations quantized to 2 places."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.config import get_settings
from app.db import get_db, now_iso, today_str
from app.tools.registry import tool

TWOPLACES = Decimal("0.01")


def money(value: Any) -> Decimal:
    try:
        quantized = Decimal(str(value)).quantize(TWOPLACES, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("invalid amount") from exc
    return quantized


def money_str(value: Any) -> str:
    return f"{money(value):.2f}"


class AddFinanceArgs(BaseModel):
    kind: Literal["income", "expense", "saving", "planned"]
    amount: float = Field(..., gt=0)
    category: str = Field(default="", max_length=80)
    note: str = Field(default="", max_length=300)
    currency: str | None = Field(default=None, max_length=8)

    @field_validator("amount")
    @classmethod
    def _finite(cls, value: float) -> float:
        money(value)
        return value


class FinanceSummaryArgs(BaseModel):
    period: Literal["day", "month", "all"] = "month"


class ListFinanceArgs(BaseModel):
    period: Literal["day", "month", "all"] = "month"
    limit: int = Field(default=20, ge=1, le=50)


def _period_clause(period: str) -> tuple[str, tuple[Any, ...]]:
    today = today_str()
    if period == "day":
        return "day=?", (today,)
    if period == "month":
        return "day LIKE ?", (today[:7] + "%",)
    return "1=1", ()


def summarize_finance(period: str = "month") -> dict[str, Any]:
    clause, params = _period_clause(period)
    totals = {
        "income": Decimal("0.00"),
        "expense": Decimal("0.00"),
        "saving": Decimal("0.00"),
        "planned": Decimal("0.00"),
    }
    with get_db() as conn:
        rows = conn.execute(
            f"SELECT kind, amount, currency FROM finance_logs WHERE {clause}",
            params,
        ).fetchall()
    currency = get_settings().default_currency
    for row in rows:
        kind = row["kind"]
        if kind in totals:
            totals[kind] += money(row["amount"])
        if row["currency"]:
            currency = row["currency"]
    net = totals["income"] - totals["expense"] - totals["saving"]
    return {
        "status": "ok",
        "period": period,
        "currency": currency,
        "income": money_str(totals["income"]),
        "expense": money_str(totals["expense"]),
        "saving": money_str(totals["saving"]),
        "planned": money_str(totals["planned"]),
        "net": money_str(net),
        "entries": len(rows),
    }


@tool(
    name="add_finance_entry",
    description="Record income, expense, saving, or planned amount. Amounts are stored exactly to 2 decimals.",
    pack="finance",
    args_model=AddFinanceArgs,
    priority=10,
)
def add_finance_entry(args: AddFinanceArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    amount = money(args.amount)
    currency = (args.currency or get_settings().default_currency).upper()
    ts = now_iso()
    day = today_str()
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO finance_logs(ts, day, kind, amount, currency, category, note)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (ts, day, args.kind, float(amount), currency, args.category.strip(), args.note.strip()),
        )
        entry_id = int(cur.lastrowid)
    return {
        "status": "ok",
        "id": entry_id,
        "kind": args.kind,
        "amount": money_str(amount),
        "currency": currency,
        "day": day,
    }


@tool(
    name="get_finance_summary",
    description="Return Decimal-accurate finance totals for day, month, or all time.",
    pack="finance",
    args_model=FinanceSummaryArgs,
    priority=20,
)
def get_finance_summary(args: FinanceSummaryArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    return summarize_finance(args.period)


@tool(
    name="list_finance_entries",
    description="List recent finance entries for day, month, or all time.",
    pack="finance",
    args_model=ListFinanceArgs,
    priority=30,
)
def list_finance_entries(args: ListFinanceArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    clause, params = _period_clause(args.period)
    with get_db() as conn:
        rows = conn.execute(
            f"""
            SELECT id, ts, day, kind, amount, currency, category, note
            FROM finance_logs WHERE {clause}
            ORDER BY id DESC LIMIT ?
            """,
            (*params, args.limit),
        ).fetchall()
    items = []
    for row in rows:
        item = {k: row[k] for k in row.keys()}
        item["amount"] = money_str(item["amount"])
        items.append(item)
    return {"status": "ok", "period": args.period, "items": items}
