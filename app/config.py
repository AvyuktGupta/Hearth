"""Env-driven settings with persisted UI overrides stored in SQLite."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

SLUG_RE_PATTERN = r"^[a-z0-9_-]{1,40}$"

# Extra generation tokens for Ollama models that think before replying.
THINKING_ALLOWANCE = 768

MIN_CTX = 512

OVERRIDE_KEYS = (
    "OLLAMA_MODEL",
    "OLLAMA_BASE_URL",
    "NUM_CTX",
    "MODEL_NUM_CTX",
    "NUM_PREDICT",
    "TEMPERATURE",
    "AUTO_SWITCH_WORKSPACE",
    "OLLAMA_DISABLE_THINK",
    "SHOW_THINKING",
    "KEEP_ALIVE",
    "LLM_PROVIDER",
    "ENABLE_WEB_SEARCH",
    "SEMANTIC_SEARCH_ENABLED",
    "MAX_TOOLS_PER_TURN",
    "MAX_TOOL_STEPS",
    "DEFAULT_CURRENCY",
)


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def data_dir() -> Path:
    raw = os.environ.get("DATA_DIR")
    return Path(raw) if raw else ROOT_DIR / "data"


def db_path() -> Path:
    return data_dir() / "assistant.db"


def memory_dir() -> Path:
    return data_dir() / "memory"


@dataclass(frozen=True)
class Settings:
    llm_provider: str
    ollama_base_url: str
    ollama_model: str
    ollama_disable_think: bool
    keep_alive: str
    num_ctx: int
    num_predict: int
    temperature: float
    max_tools_per_turn: int
    max_tool_steps: int
    auto_switch_workspace: bool
    enable_web_search: bool
    semantic_search_enabled: bool
    openai_compat_base_url: str
    openai_compat_api_key: str
    openai_compat_model: str
    default_currency: str
    host: str
    port: int
    show_thinking: bool
    generation_reserve: int = 700
    keenable_api_key: str = ""
    tavily_api_key: str = ""

    @property
    def model_configured(self) -> bool:
        if self.llm_provider == "openai_compat":
            return bool(self.openai_compat_model and self.openai_compat_base_url)
        return bool(self.ollama_model.strip())


def _env_map() -> dict[str, str]:
    return {
        "LLM_PROVIDER": os.getenv("LLM_PROVIDER", "ollama"),
        "OLLAMA_BASE_URL": os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
        "OLLAMA_MODEL": os.getenv("OLLAMA_MODEL", ""),
        "OLLAMA_DISABLE_THINK": os.getenv("OLLAMA_DISABLE_THINK", "false"),
        "KEEP_ALIVE": os.getenv("KEEP_ALIVE", "30m"),
        "NUM_CTX": os.getenv("NUM_CTX", "4096"),
        "NUM_PREDICT": os.getenv("NUM_PREDICT", "512"),
        "TEMPERATURE": os.getenv("TEMPERATURE", "0.3"),
        "MAX_TOOLS_PER_TURN": os.getenv("MAX_TOOLS_PER_TURN", "6"),
        "MAX_TOOL_STEPS": os.getenv("MAX_TOOL_STEPS", "4"),
        "AUTO_SWITCH_WORKSPACE": os.getenv("AUTO_SWITCH_WORKSPACE", "false"),
        "ENABLE_WEB_SEARCH": os.getenv("ENABLE_WEB_SEARCH", "true"),
        "KEENABLE_API_KEY": os.getenv("KEENABLE_API_KEY", ""),
        "TAVILY_API_KEY": os.getenv("TAVILY_API_KEY", ""),
        "SEMANTIC_SEARCH_ENABLED": os.getenv("SEMANTIC_SEARCH_ENABLED", "false"),
        "OPENAI_COMPAT_BASE_URL": os.getenv("OPENAI_COMPAT_BASE_URL", ""),
        "OPENAI_COMPAT_API_KEY": os.getenv("OPENAI_COMPAT_API_KEY", ""),
        "OPENAI_COMPAT_MODEL": os.getenv("OPENAI_COMPAT_MODEL", ""),
        "DEFAULT_CURRENCY": os.getenv("DEFAULT_CURRENCY", "INR"),
        "HOST": os.getenv("HOST", "127.0.0.1"),
        "PORT": os.getenv("PORT", "8000"),
        "SHOW_THINKING": os.getenv("SHOW_THINKING", "true"),
    }


def _from_map(values: dict[str, str]) -> Settings:
    return Settings(
        llm_provider=(values.get("LLM_PROVIDER") or "ollama").strip().lower(),
        ollama_base_url=(values.get("OLLAMA_BASE_URL") or "http://localhost:11434").rstrip("/"),
        ollama_model=(values.get("OLLAMA_MODEL") or "").strip(),
        ollama_disable_think=_as_bool(values.get("OLLAMA_DISABLE_THINK"), False),
        keep_alive=values.get("KEEP_ALIVE") or "30m",
        num_ctx=max(512, _as_int(values.get("NUM_CTX"), 4096)),
        num_predict=max(32, _as_int(values.get("NUM_PREDICT"), 512)),
        temperature=_as_float(values.get("TEMPERATURE"), 0.3),
        max_tools_per_turn=max(1, min(6, _as_int(values.get("MAX_TOOLS_PER_TURN"), 6))),
        max_tool_steps=max(1, min(8, _as_int(values.get("MAX_TOOL_STEPS"), 4))),
        auto_switch_workspace=_as_bool(values.get("AUTO_SWITCH_WORKSPACE"), False),
        enable_web_search=_as_bool(values.get("ENABLE_WEB_SEARCH"), True),
        keenable_api_key=(values.get("KEENABLE_API_KEY") or "").strip(),
        tavily_api_key=(values.get("TAVILY_API_KEY") or "").strip(),
        semantic_search_enabled=_as_bool(values.get("SEMANTIC_SEARCH_ENABLED"), False),
        openai_compat_base_url=(values.get("OPENAI_COMPAT_BASE_URL") or "").rstrip("/"),
        openai_compat_api_key=values.get("OPENAI_COMPAT_API_KEY") or "",
        openai_compat_model=(values.get("OPENAI_COMPAT_MODEL") or "").strip(),
        default_currency=(values.get("DEFAULT_CURRENCY") or "INR").strip() or "INR",
        host=values.get("HOST") or "127.0.0.1",
        port=_as_int(values.get("PORT"), 8000),
        show_thinking=_as_bool(values.get("SHOW_THINKING"), True),
    )


# (provider, base_url, model) -> maximum context reported by the model server.
_ctx_limits: dict[tuple[str, str, str], int] = {}


def active_model(settings: Settings) -> str:
    if settings.llm_provider == "openai_compat":
        return settings.openai_compat_model
    return settings.ollama_model


def _ctx_choice_key(settings: Settings) -> str:
    model = active_model(settings)
    if model and settings.llm_provider == "openai_compat":
        return f"openai_compat:{model}"
    return model


def ctx_limit_key(settings: Settings) -> tuple[str, str, str]:
    if settings.llm_provider == "openai_compat":
        return ("openai_compat", settings.openai_compat_base_url, settings.openai_compat_model)
    return ("ollama", settings.ollama_base_url, settings.ollama_model)


def ctx_limit(settings: Settings) -> int | None:
    return _ctx_limits.get(ctx_limit_key(settings))


def set_ctx_limit(settings: Settings, limit: int | None) -> None:
    key = ctx_limit_key(settings)
    if _ctx_limits.get(key) == limit:
        return
    if limit is None:
        _ctx_limits.pop(key, None)
    else:
        _ctx_limits[key] = limit
    refresh_settings()


def default_ctx() -> int:
    return max(MIN_CTX, _as_int(os.getenv("NUM_CTX"), 4096))


def _ctx_choices(raw: str | None) -> dict[str, int]:
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): max(MIN_CTX, v) for k, v in ((k, _as_int(v, 0)) for k, v in data.items()) if v > 0}


def _resolve_ctx(settings: Settings, overrides: dict[str, str]) -> int:
    key = _ctx_choice_key(settings)
    choices = _ctx_choices(overrides.get("MODEL_NUM_CTX"))
    if key in choices:
        return choices[key]
    legacy = overrides.get("NUM_CTX")
    if legacy is not None:
        # A single saved NUM_CTX from older versions belongs to the model then active.
        owner = _ctx_choice_key(_from_map({**_env_map(), **overrides}))
        if key == owner or not owner:
            return max(MIN_CTX, _as_int(legacy, 4096))
    return default_ctx()


def chosen_ctx(settings: Settings) -> int:
    """The context size chosen for this model, before clamping to its limit."""
    return _resolve_ctx(settings, _read_db_overrides())


def load_settings(db_overrides: dict[str, str] | None = None) -> Settings:
    values = _env_map()
    overrides = {
        key: str(value)
        for key, value in (db_overrides or {}).items()
        if key in OVERRIDE_KEYS and value is not None
    }
    values.update(overrides)
    settings = _from_map(values)
    num_ctx = _resolve_ctx(settings, overrides)
    limit = _ctx_limits.get(ctx_limit_key(settings))
    if limit:
        num_ctx = min(num_ctx, limit)
    return replace(settings, num_ctx=num_ctx)


_cached: Settings | None = None


def get_settings() -> Settings:
    global _cached
    if _cached is None:
        _cached = load_settings(_read_db_overrides())
    return _cached


def refresh_settings() -> Settings:
    global _cached
    _cached = load_settings(_read_db_overrides())
    return _cached


def _read_db_overrides() -> dict[str, str]:
    path = db_path()
    if not path.exists():
        return {}
    try:
        import sqlite3

        conn = sqlite3.connect(path)
        try:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
        except sqlite3.Error:
            return {}
        finally:
            conn.close()
        return {str(k): str(v) for k, v in rows}
    except Exception:
        return {}


def persist_overrides(updates: dict[str, Any]) -> Settings:
    """Write non-secret runtime settings to SQLite. Never writes API keys."""
    from app.db import get_db

    clean: dict[str, str] = {}
    for key, value in updates.items():
        env_key = key.upper()
        if env_key not in OVERRIDE_KEYS:
            continue
        if isinstance(value, bool):
            clean[env_key] = "true" if value else "false"
        else:
            clean[env_key] = str(value).strip()

    drop_legacy_ctx = False
    if {"NUM_CTX", "OLLAMA_MODEL", "LLM_PROVIDER"} & clean.keys():
        stored = _read_db_overrides()
        before = _ctx_choice_key(load_settings(stored))
        after = _ctx_choice_key(load_settings({**stored, **clean}))
        choices = _ctx_choices(stored.get("MODEL_NUM_CTX"))
        requested = clean.pop("NUM_CTX", None)
        legacy_owner = before or after
        if "NUM_CTX" in stored and legacy_owner:
            choices.setdefault(legacy_owner, max(MIN_CTX, _as_int(stored["NUM_CTX"], 4096)))
            drop_legacy_ctx = True
        if requested is not None:
            if after:
                choices[after] = max(MIN_CTX, _as_int(requested, 4096))
            else:
                clean["NUM_CTX"] = requested
        if choices:
            clean["MODEL_NUM_CTX"] = json.dumps(choices)

    with get_db() as conn:
        if drop_legacy_ctx:
            conn.execute("DELETE FROM settings WHERE key='NUM_CTX'")
        for key, value in clean.items():
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
    return refresh_settings()


def scale_budget(base_tokens: int, num_ctx: int) -> int:
    """Scale a 4096-relative budget when the user raises NUM_CTX."""
    return max(32, int(round(base_tokens * (num_ctx / 4096))))


def with_overrides(**kwargs: Any) -> Settings:
    return replace(get_settings(), **kwargs)
