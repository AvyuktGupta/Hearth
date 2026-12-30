"""Env-driven settings with persisted UI overrides stored in SQLite."""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

SLUG_RE_PATTERN = r"^[a-z0-9_-]{1,40}$"

OVERRIDE_KEYS = (
    "OLLAMA_MODEL",
    "OLLAMA_BASE_URL",
    "NUM_CTX",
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
        "OLLAMA_DISABLE_THINK": os.getenv("OLLAMA_DISABLE_THINK", "true"),
        "KEEP_ALIVE": os.getenv("KEEP_ALIVE", "30m"),
        "NUM_CTX": os.getenv("NUM_CTX", "4096"),
        "NUM_PREDICT": os.getenv("NUM_PREDICT", "512"),
        "TEMPERATURE": os.getenv("TEMPERATURE", "0.3"),
        "MAX_TOOLS_PER_TURN": os.getenv("MAX_TOOLS_PER_TURN", "6"),
        "MAX_TOOL_STEPS": os.getenv("MAX_TOOL_STEPS", "4"),
        "AUTO_SWITCH_WORKSPACE": os.getenv("AUTO_SWITCH_WORKSPACE", "false"),
        "ENABLE_WEB_SEARCH": os.getenv("ENABLE_WEB_SEARCH", "false"),
        "SEMANTIC_SEARCH_ENABLED": os.getenv("SEMANTIC_SEARCH_ENABLED", "false"),
        "OPENAI_COMPAT_BASE_URL": os.getenv("OPENAI_COMPAT_BASE_URL", ""),
        "OPENAI_COMPAT_API_KEY": os.getenv("OPENAI_COMPAT_API_KEY", ""),
        "OPENAI_COMPAT_MODEL": os.getenv("OPENAI_COMPAT_MODEL", ""),
        "DEFAULT_CURRENCY": os.getenv("DEFAULT_CURRENCY", "INR"),
        "HOST": os.getenv("HOST", "127.0.0.1"),
        "PORT": os.getenv("PORT", "8000"),
        "SHOW_THINKING": os.getenv("SHOW_THINKING", "false"),
    }


def _from_map(values: dict[str, str]) -> Settings:
    return Settings(
        llm_provider=(values.get("LLM_PROVIDER") or "ollama").strip().lower(),
        ollama_base_url=(values.get("OLLAMA_BASE_URL") or "http://localhost:11434").rstrip("/"),
        ollama_model=(values.get("OLLAMA_MODEL") or "").strip(),
        ollama_disable_think=_as_bool(values.get("OLLAMA_DISABLE_THINK"), True),
        keep_alive=values.get("KEEP_ALIVE") or "30m",
        num_ctx=max(512, _as_int(values.get("NUM_CTX"), 4096)),
        num_predict=max(32, _as_int(values.get("NUM_PREDICT"), 512)),
        temperature=_as_float(values.get("TEMPERATURE"), 0.3),
        max_tools_per_turn=max(1, min(6, _as_int(values.get("MAX_TOOLS_PER_TURN"), 6))),
        max_tool_steps=max(1, min(8, _as_int(values.get("MAX_TOOL_STEPS"), 4))),
        auto_switch_workspace=_as_bool(values.get("AUTO_SWITCH_WORKSPACE"), False),
        enable_web_search=_as_bool(values.get("ENABLE_WEB_SEARCH"), False),
        semantic_search_enabled=_as_bool(values.get("SEMANTIC_SEARCH_ENABLED"), False),
        openai_compat_base_url=(values.get("OPENAI_COMPAT_BASE_URL") or "").rstrip("/"),
        openai_compat_api_key=values.get("OPENAI_COMPAT_API_KEY") or "",
        openai_compat_model=(values.get("OPENAI_COMPAT_MODEL") or "").strip(),
        default_currency=(values.get("DEFAULT_CURRENCY") or "INR").strip() or "INR",
        host=values.get("HOST") or "127.0.0.1",
        port=_as_int(values.get("PORT"), 8000),
        show_thinking=_as_bool(values.get("SHOW_THINKING"), False),
    )


def load_settings(db_overrides: dict[str, str] | None = None) -> Settings:
    values = _env_map()
    if db_overrides:
        for key, value in db_overrides.items():
            if key in OVERRIDE_KEYS and value is not None:
                values[key] = str(value)
    return _from_map(values)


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

    with get_db() as conn:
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
