"""Tool registration, pack filtering, Pydantic validation, and audit logging."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from app.config import get_settings
from app.db import get_db, now_iso

Handler = Callable[[BaseModel, dict[str, Any]], dict[str, Any]]


@dataclass
class ToolSpec:
    name: str
    description: str
    pack: str
    args_model: type[BaseModel]
    handler: Handler
    priority: int = 100


REGISTRY: dict[str, ToolSpec] = {}


def tool(
    name: str,
    description: str,
    pack: str,
    args_model: type[BaseModel],
    priority: int = 100,
) -> Callable[[Handler], Handler]:
    def decorator(fn: Handler) -> Handler:
        REGISTRY[name] = ToolSpec(
            name=name,
            description=description,
            pack=pack,
            args_model=args_model,
            handler=fn,
            priority=priority,
        )
        return fn

    return decorator


def _ensure_loaded() -> None:
    if REGISTRY:
        return
    from app.tools import core_memory as _core_memory  # noqa: F401
    from app.tools import finance_tools as _finance_tools  # noqa: F401
    from app.tools import health_tools as _health_tools  # noqa: F401
    from app.tools import math_tool as _math_tool  # noqa: F401
    from app.tools import scheduler_tools as _scheduler_tools  # noqa: F401
    from app.tools import web_tools as _web_tools  # noqa: F401


def list_tools_for_workspace(packs: list[str]) -> list[ToolSpec]:
    _ensure_loaded()
    settings = get_settings()
    allowed_packs = list(packs)
    if settings.enable_web_search and "web" not in allowed_packs:
        allowed_packs.append("web")
    if not settings.enable_web_search:
        allowed_packs = [p for p in allowed_packs if p != "web"]

    pack_rank = {name: index for index, name in enumerate(allowed_packs)}
    by_pack: dict[str, list[ToolSpec]] = {name: [] for name in allowed_packs}
    for spec in REGISTRY.values():
        if spec.pack in by_pack:
            by_pack[spec.pack].append(spec)
    for pack_tools in by_pack.values():
        pack_tools.sort(key=lambda spec: (spec.priority, spec.name))

    # Give every attached pack one slot first so math/scheduler are not
    # crowded out by a large primary pack, then fill remaining slots in
    # workspace pack order.
    selected: list[ToolSpec] = []
    seen: set[str] = set()
    for pack in allowed_packs:
        if by_pack[pack] and len(selected) < settings.max_tools_per_turn:
            selected.append(by_pack[pack][0])
            seen.add(by_pack[pack][0].name)
    for pack in allowed_packs:
        for spec in by_pack[pack]:
            if spec.name in seen:
                continue
            if len(selected) >= settings.max_tools_per_turn:
                break
            selected.append(spec)
            seen.add(spec.name)
        if len(selected) >= settings.max_tools_per_turn:
            break
    selected.sort(key=lambda spec: (pack_rank[spec.pack], spec.priority, spec.name))
    return selected


def list_tool_schemas(packs: list[str]) -> list[dict[str, Any]]:
    schemas = []
    for spec in list_tools_for_workspace(packs):
        schema = spec.args_model.model_json_schema()
        schema.pop("title", None)
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": schema,
                },
            }
        )
    return schemas


def execute_tool(
    name: str,
    raw_args: Any,
    ctx: dict[str, Any],
) -> dict[str, Any]:
    _ensure_loaded()
    started = time.perf_counter()
    spec = REGISTRY.get(name)
    success = 0
    result: dict[str, Any]
    parsed_args: dict[str, Any] = {}

    if spec is None:
        result = {"status": "error", "error": f"unknown tool '{name}'"}
    else:
        packs = ctx.get("tool_packs") or []
        allowed = {item.name for item in list_tools_for_workspace(packs)}
        # Allow execution of any registered tool in the workspace packs, even if
        # it was trimmed from the 6-schema cap, so slash/UI paths stay consistent.
        pack_allowed = spec.pack in set(packs) or (
            spec.pack == "web" and get_settings().enable_web_search
        )
        if name not in allowed and not pack_allowed:
            result = {
                "status": "error",
                "error": f"tool '{name}' is not enabled in this workspace",
            }
        else:
            try:
                if isinstance(raw_args, str):
                    raw_args = json.loads(raw_args) if raw_args.strip() else {}
                if raw_args is None:
                    raw_args = {}
                if not isinstance(raw_args, dict):
                    raise ValueError("tool arguments must be a JSON object")
                model = spec.args_model.model_validate(raw_args)
                parsed_args = model.model_dump()
                result = spec.handler(model, ctx)
                if not isinstance(result, dict):
                    result = {"status": "ok", "result": result}
                success = 1 if result.get("status") != "error" else 0
            except json.JSONDecodeError:
                result = {
                    "status": "validation_error",
                    "fix": "Arguments must be valid JSON. Retry with a JSON object.",
                }
            except ValidationError as exc:
                issues = []
                for err in exc.errors():
                    loc = ".".join(str(part) for part in err.get("loc", ()))
                    issues.append(f"{loc}: {err.get('msg')}")
                result = {
                    "status": "validation_error",
                    "fix": "; ".join(issues) or "Check required fields and types.",
                }
            except Exception as exc:  # noqa: BLE001 — tool errors must not crash chat
                result = {"status": "error", "error": str(exc)}

    latency_ms = int((time.perf_counter() - started) * 1000)
    _audit(name, parsed_args or raw_args, result, success, latency_ms, ctx)
    result["_latency_ms"] = latency_ms
    return result


def _audit(
    name: str,
    args: Any,
    result: dict[str, Any],
    success: int,
    latency_ms: int,
    ctx: dict[str, Any],
) -> None:
    payload = dict(result)
    payload.pop("_latency_ms", None)
    try:
        args_json = json.dumps(args, default=str)[:4000]
        result_json = json.dumps(payload, default=str)[:4000]
    except TypeError:
        args_json = str(args)[:4000]
        result_json = str(payload)[:4000]
    try:
        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO tool_audit_log(
                    ts, thread_id, workspace_slug, tool_name, args_json,
                    result_json, success, latency_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now_iso(),
                    ctx.get("thread_id"),
                    ctx.get("workspace_slug"),
                    name,
                    args_json,
                    result_json,
                    success,
                    latency_ms,
                ),
            )
    except Exception:
        return
