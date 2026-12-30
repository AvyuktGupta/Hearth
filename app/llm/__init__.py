"""LLM provider factory. Switch brains by changing LLM_PROVIDER in .env."""

from __future__ import annotations

from app.config import Settings, get_settings
from app.llm.base import LLMProvider
from app.llm.ollama_provider import OllamaProvider
from app.llm.openai_compat import OpenAICompatProvider


def get_provider(settings: Settings | None = None) -> LLMProvider:
    cfg = settings or get_settings()
    if cfg.llm_provider == "openai_compat":
        return OpenAICompatProvider(cfg)
    return OllamaProvider(cfg)
