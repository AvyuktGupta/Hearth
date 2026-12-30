"""OpenAI-compatible adapter for a later vLLM / llama.cpp / remote upgrade.

Disabled unless LLM_PROVIDER=openai_compat. Switching from local Ollama then
requires only .env changes: OPENAI_COMPAT_BASE_URL, OPENAI_COMPAT_API_KEY,
and OPENAI_COMPAT_MODEL.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.config import Settings
from app.llm.base import LLMNotConfigured, LLMProvider, LLMUnreachable
from app.llm.ollama_provider import normalize_tool_calls
from app.llm.thinking import parse_message


class OpenAICompatProvider(LLMProvider):
    name = "openai_compat"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = (settings.openai_compat_base_url or "").rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.settings.openai_compat_api_key:
            headers["Authorization"] = f"Bearer {self.settings.openai_compat_api_key}"
        return headers

    def _require(self) -> None:
        if not self.base_url or not self.settings.openai_compat_model:
            raise LLMNotConfigured(
                "OpenAI-compatible provider needs OPENAI_COMPAT_BASE_URL and OPENAI_COMPAT_MODEL."
            )

    async def health(self) -> dict[str, Any]:
        try:
            models = await self.list_models()
            return {
                "ok": True,
                "reachable": True,
                "provider": self.name,
                "base_url": self.base_url,
                "models": models,
            }
        except (LLMUnreachable, LLMNotConfigured) as exc:
            return {
                "ok": False,
                "reachable": False,
                "provider": self.name,
                "base_url": self.base_url,
                "error": str(exc),
                "models": [],
            }

    async def list_models(self) -> list[str]:
        self._require()
        data = await self._get("/v1/models")
        names = []
        for item in data.get("data") or []:
            if item.get("id"):
                names.append(str(item["id"]))
        if self.settings.openai_compat_model and self.settings.openai_compat_model not in names:
            names.insert(0, self.settings.openai_compat_model)
        return names

    async def process_status(self) -> dict[str, Any]:
        health = await self.health()
        return {
            "loaded": bool(health.get("reachable")),
            "model": self.settings.openai_compat_model or None,
            "gpu_percent": None,
            "size_vram": None,
            "size": None,
            "partial_cpu": False,
        }

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        self._require()
        payload: dict[str, Any] = {
            "model": self.settings.openai_compat_model,
            "messages": messages,
            "temperature": self.settings.temperature,
            "max_tokens": self.settings.num_predict,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
        data = await self._post("/v1/chat/completions", payload)
        choice = ((data.get("choices") or [{}])[0]).get("message") or {}
        content, thinking = parse_message(choice)
        return {
            "content": content,
            "thinking": thinking,
            "tool_calls": normalize_tool_calls(choice.get("tool_calls")),
            "raw": data,
        }

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        # Tool loops stay non-streaming; this path is for the final text reply.
        result = await self.chat(messages, tools=tools)
        content = result.get("content") or ""
        thinking = result.get("thinking") or []
        for item in thinking:
            if item["kind"] == "thinking":
                yield {"type": "thinking", "content": item["text"]}
        if content:
            yield {"type": "token", "content": content}
        yield {
            "type": "done",
            "content": content,
            "thinking": thinking,
            "tool_calls": result.get("tool_calls") or [],
        }

    async def _get(self, path: str) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=3.0)) as client:
                response = await client.get(f"{self.base_url}{path}", headers=self._headers())
                if response.status_code >= 400:
                    raise LLMUnreachable(
                        f"OpenAI-compatible server failed ({response.status_code})"
                    )
                return response.json()
        except httpx.RequestError as exc:
            raise LLMUnreachable(
                f"OpenAI-compatible server unreachable at {self.base_url}"
            ) from exc

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=3.0)) as client:
                response = await client.post(
                    f"{self.base_url}{path}", headers=self._headers(), json=payload
                )
                if response.status_code >= 400:
                    raise LLMUnreachable(
                        f"OpenAI-compatible chat failed ({response.status_code}): {response.text[:240]}"
                    )
                return response.json()
        except httpx.RequestError as exc:
            raise LLMUnreachable(
                f"OpenAI-compatible server unreachable at {self.base_url}"
            ) from exc
