"""Ollama /api/chat, /api/tags, and /api/ps client with think-flag fallback."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.config import Settings
from app.llm.base import LLMNotConfigured, LLMProvider, LLMUnreachable

THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
UNREACHABLE = (
    "Ollama unreachable at {url} — start Ollama and verify your model tag."
)
# Remember across requests if this Ollama build rejects the think field.
_THINK_FIELD_SUPPORTED = True


def _mark_think_unsupported() -> None:
    global _THINK_FIELD_SUPPORTED
    _THINK_FIELD_SUPPORTED = False


def strip_think(text: str) -> str:
    if not text:
        return ""
    cleaned = THINK_RE.sub("", text)
    return cleaned.strip()


def normalize_tool_calls(raw: Any) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    if not raw:
        return calls
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            continue
        fn = item.get("function") if isinstance(item.get("function"), dict) else item
        name = fn.get("name") or item.get("name")
        arguments = fn.get("arguments", item.get("arguments", {}))
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments) if arguments.strip() else {}
            except json.JSONDecodeError:
                arguments = {"_raw": arguments, "_malformed": True}
        if not name:
            continue
        calls.append(
            {
                "id": item.get("id") or f"call_{index}",
                "name": name,
                "arguments": arguments if isinstance(arguments, dict) else {"_malformed": True},
            }
        )
    return calls


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = settings.ollama_base_url.rstrip("/")

    def _timeout(self) -> httpx.Timeout:
        return httpx.Timeout(120.0, connect=3.0)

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
        except LLMUnreachable as exc:
            return {
                "ok": False,
                "reachable": False,
                "provider": self.name,
                "base_url": self.base_url,
                "error": str(exc),
                "models": [],
            }

    async def list_models(self) -> list[str]:
        data = await self._get("/api/tags")
        models = []
        for item in data.get("models") or []:
            tag = item.get("name") or item.get("model")
            if tag:
                models.append(str(tag))
        return models

    async def process_status(self) -> dict[str, Any]:
        try:
            data = await self._get("/api/ps")
        except LLMUnreachable:
            return {
                "loaded": False,
                "model": None,
                "gpu_percent": None,
                "size_vram": None,
                "size": None,
                "partial_cpu": False,
            }
        models = data.get("models") or []
        chosen = None
        wanted = self.settings.ollama_model
        for item in models:
            name = item.get("name") or item.get("model")
            if wanted and name == wanted:
                chosen = item
                break
        if chosen is None and models:
            chosen = models[0]
        if not chosen:
            return {
                "loaded": False,
                "model": None,
                "gpu_percent": None,
                "size_vram": None,
                "size": None,
                "partial_cpu": False,
            }
        size = chosen.get("size") or 0
        size_vram = chosen.get("size_vram") or 0
        gpu_percent = None
        if size:
            gpu_percent = round((float(size_vram) / float(size)) * 100, 1)
        partial = bool(gpu_percent is not None and gpu_percent < 99.0)
        return {
            "loaded": True,
            "model": chosen.get("name") or chosen.get("model"),
            "gpu_percent": gpu_percent,
            "size_vram": size_vram,
            "size": size,
            "partial_cpu": partial,
            "expires_at": chosen.get("expires_at"),
        }

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        payload = self._payload(messages, tools, stream=False)
        data = await self._post_chat(payload)
        message = data.get("message") or {}
        content = message.get("content") or ""
        if not self.settings.show_thinking:
            content = strip_think(content)
        return {
            "content": content,
            "tool_calls": normalize_tool_calls(message.get("tool_calls")),
            "raw": data,
        }

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        payload = self._payload(messages, tools, stream=True)
        url = f"{self.base_url}/api/chat"
        collected = ""
        tool_calls: list[dict[str, Any]] = []
        try:
            async with httpx.AsyncClient(timeout=self._timeout()) as client:
                async with client.stream("POST", url, json=payload) as response:
                    if response.status_code == 400 and "think" in payload:
                        _mark_think_unsupported()
                        payload.pop("think", None)
                        async with client.stream("POST", url, json=payload) as retry:
                            async for event in self._iter_stream(retry):
                                if event["type"] == "token":
                                    collected += event.get("content") or ""
                                if event["type"] == "tool_calls":
                                    tool_calls = event.get("tool_calls") or []
                                yield event
                        return
                    if response.status_code >= 400:
                        body = (await response.aread()).decode("utf-8", "replace")
                        raise LLMUnreachable(
                            f"Ollama chat failed ({response.status_code}): {body[:240]}"
                        )
                    async for event in self._iter_stream(response):
                        if event["type"] == "token":
                            collected += event.get("content") or ""
                        if event["type"] == "tool_calls":
                            tool_calls = event.get("tool_calls") or []
                        yield event
        except httpx.RequestError as exc:
            raise LLMUnreachable(UNREACHABLE.format(url=self.base_url)) from exc
        final = collected if self.settings.show_thinking else strip_think(collected)
        yield {"type": "done", "content": final, "tool_calls": tool_calls}

    async def _iter_stream(self, response: httpx.Response) -> AsyncIterator[dict[str, Any]]:
        async for line in response.aiter_lines():
            if not line:
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue
            message = data.get("message") or {}
            calls = normalize_tool_calls(message.get("tool_calls"))
            if calls:
                yield {"type": "tool_calls", "tool_calls": calls}
            token = message.get("content") or ""
            if token:
                yield {"type": "token", "content": token}
            if data.get("done"):
                break

    def _payload(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        stream: bool,
    ) -> dict[str, Any]:
        if not self.settings.ollama_model:
            raise LLMNotConfigured(
                "OLLAMA_MODEL is unset. Pick an installed tag in Settings."
            )
        payload: dict[str, Any] = {
            "model": self.settings.ollama_model,
            "messages": messages,
            "stream": stream,
            "keep_alive": self.settings.keep_alive,
            "options": {
                "num_ctx": self.settings.num_ctx,
                "num_predict": self.settings.num_predict,
                "temperature": self.settings.temperature,
            },
        }
        if tools:
            payload["tools"] = tools
        if self.settings.ollama_disable_think and _THINK_FIELD_SUPPORTED:
            payload["think"] = False
        return payload

    async def _post_chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}/api/chat"
        try:
            async with httpx.AsyncClient(timeout=self._timeout()) as client:
                response = await client.post(url, json=payload)
                if response.status_code == 400 and "think" in payload:
                    _mark_think_unsupported()
                    payload = dict(payload)
                    payload.pop("think", None)
                    response = await client.post(url, json=payload)
                if response.status_code >= 400:
                    raise LLMUnreachable(
                        f"Ollama chat failed ({response.status_code}): {response.text[:240]}"
                    )
                return response.json()
        except httpx.RequestError as exc:
            raise LLMUnreachable(UNREACHABLE.format(url=self.base_url)) from exc

    async def _get(self, path: str) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=2.0)) as client:
                response = await client.get(url)
                if response.status_code >= 400:
                    raise LLMUnreachable(
                        f"Ollama request failed ({response.status_code}) at {url}"
                    )
                return response.json()
        except httpx.RequestError as exc:
            raise LLMUnreachable(UNREACHABLE.format(url=self.base_url)) from exc
