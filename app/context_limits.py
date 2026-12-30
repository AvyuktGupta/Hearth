"""Discover how much context a model supports and describe the allowed range."""

from __future__ import annotations

import time
from dataclasses import replace
from typing import Any

import httpx

from app import config
from app.config import MIN_CTX, Settings

# Upper bound offered when the server does not report a model's limit.
FALLBACK_MAX_CTX = 131072
_KNOWN_TTL = 300.0
_UNKNOWN_TTL = 20.0

# limit key -> (expires_at, max context or None)
_cache: dict[tuple[str, str, str], tuple[float, int | None]] = {}


def _positive(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _same_ollama_tag(a: str, b: str) -> bool:
    def norm(tag: str) -> str:
        tag = tag.strip().lower()
        return tag if ":" in tag.rsplit("/", 1)[-1] else f"{tag}:latest"

    return norm(a) == norm(b)


def ollama_show_limit(data: dict[str, Any]) -> int | None:
    info = data.get("model_info") or {}
    if not isinstance(info, dict):
        return None
    arch = info.get("general.architecture")
    if arch:
        found = _positive(info.get(f"{arch}.context_length"))
        if found:
            return found
    for key, value in info.items():
        # Top-level "<arch>.context_length" only; skips vision and rope variants.
        if key.endswith(".context_length") and key.count(".") == 1:
            found = _positive(value)
            if found:
                return found
    return None


def openai_model_limit(item: dict[str, Any]) -> int | None:
    for key in ("max_model_len", "context_length", "context_window", "max_context_length"):
        found = _positive(item.get(key))
        if found:
            return found
    meta = item.get("meta")
    if isinstance(meta, dict):
        return _positive(meta.get("n_ctx")) or _positive(meta.get("n_ctx_train"))
    return None


async def _ollama_limit(client: httpx.AsyncClient, base_url: str, model: str) -> int | None:
    response = await client.get(f"{base_url}/api/tags")
    response.raise_for_status()
    for item in response.json().get("models") or []:
        tag = str(item.get("name") or item.get("model") or "")
        if _same_ollama_tag(tag, model):
            found = _positive((item.get("details") or {}).get("context_length"))
            if found:
                return found
            break
    # Older Ollama releases only report the limit through /api/show.
    response = await client.post(f"{base_url}/api/show", json={"model": model, "name": model})
    response.raise_for_status()
    return ollama_show_limit(response.json())


async def _openai_limit(client: httpx.AsyncClient, settings: Settings) -> int | None:
    headers = {}
    if settings.openai_compat_api_key:
        headers["Authorization"] = f"Bearer {settings.openai_compat_api_key}"
    response = await client.get(f"{settings.openai_compat_base_url}/v1/models", headers=headers)
    response.raise_for_status()
    for item in response.json().get("data") or []:
        if item.get("id") == settings.openai_compat_model:
            return openai_model_limit(item)
    return None


async def model_max_ctx(settings: Settings) -> int | None:
    """Return the model's maximum context in tokens, or None if unknown."""
    if not settings.model_configured:
        return None
    key = config.ctx_limit_key(settings)
    cached = _cache.get(key)
    now = time.monotonic()
    if cached and cached[0] > now:
        return cached[1]
    limit: int | None = None
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=2.0)) as client:
            if settings.llm_provider == "openai_compat":
                limit = await _openai_limit(client, settings)
            else:
                limit = await _ollama_limit(client, settings.ollama_base_url, settings.ollama_model)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, AttributeError, TypeError):
        # Keep the last known limit through a temporary outage.
        limit = cached[1] if cached else None
        _cache[key] = (now + _UNKNOWN_TTL, limit)
        return limit
    _cache[key] = (now + (_KNOWN_TTL if limit else _UNKNOWN_TTL), limit)
    config.set_ctx_limit(settings, limit)
    return limit


async def synced_settings() -> Settings:
    """Active settings with NUM_CTX clamped to the active model's limit."""
    await model_max_ctx(config.get_settings())
    return config.get_settings()


def for_model(
    settings: Settings,
    model: str | None = None,
    base_url: str | None = None,
    provider: str | None = None,
) -> Settings:
    """Settings as they would be if another Ollama model were selected."""
    if provider:
        settings = replace(settings, llm_provider=provider)
    if settings.llm_provider == "openai_compat":
        return settings
    return replace(
        settings,
        ollama_model=settings.ollama_model if model is None else model.strip(),
        ollama_base_url=(base_url or settings.ollama_base_url).strip().rstrip("/"),
    )


def describe(settings: Settings, limit: int | None) -> dict[str, Any]:
    chosen = config.chosen_ctx(settings)
    high = limit or max(FALLBACK_MAX_CTX, chosen)
    low = min(MIN_CTX, high)
    return {
        "model": config.active_model(settings),
        "min": low,
        "max": high,
        "known": limit is not None,
        "default": max(low, min(high, config.default_ctx())),
        "num_ctx": max(low, min(high, chosen)),
    }


def describe_context(settings: Settings) -> dict[str, Any]:
    """Allowed range using only the limit already discovered."""
    return describe(settings, config.ctx_limit(settings))


async def context_range(settings: Settings) -> dict[str, Any]:
    return describe(settings, await model_max_ctx(settings))
