"""Ollama /api/chat, /api/tags, and /api/ps client with think-flag fallback."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.config import THINKING_ALLOWANCE, Settings
from app.llm.base import LLMError, LLMNotConfigured, LLMProvider, LLMUnreachable
from app.llm.thinking import StreamSplitter, block, parse_message, reasoning_from

UNREACHABLE = (
    "Ollama unreachable at {url} — start Ollama and verify your model tag."
)
# (base_url, model) pairs for which Ollama rejects the think field.
_THINK_REJECTED: set[tuple[str, str]] = set()
# (base_url, model) -> whether the model advertises the thinking capability.
_THINK_CAPABLE: dict[tuple[str, str], bool] = {}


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


def _same_model(a: str | None, b: str | None) -> bool:
    def full(tag: str | None) -> str:
        tag = (tag or "").strip().lower()
        return tag if ":" in tag.rsplit("/", 1)[-1] else f"{tag}:latest"

    return bool(a and b) and full(a) == full(b)


class OllamaProvider(LLMProvider):
    name = "ollama"
    can_toggle_model = True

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
            if _same_model(name, wanted):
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

    async def _loaded_models(self) -> list[str]:
        data = await self._get("/api/ps")
        return [str(item.get("name") or item.get("model") or "") for item in data.get("models") or []]

    async def _post_empty_chat(self, payload: dict[str, Any], action: str) -> None:
        """An empty message list makes Ollama only load or unload the model."""
        try:
            async with httpx.AsyncClient(timeout=self._timeout()) as client:
                response = await client.post(f"{self.base_url}/api/chat", json=payload)
        except httpx.ReadTimeout as exc:
            raise LLMError(f"Ollama took too long to {action} {payload['model']}.") from exc
        except httpx.RequestError as exc:
            raise LLMUnreachable(UNREACHABLE.format(url=self.base_url)) from exc
        if response.status_code >= 400:
            try:
                detail = str(response.json().get("error") or response.text)
            except (ValueError, AttributeError):
                detail = response.text
            raise LLMError(
                f"Ollama could not {action} {payload['model']} ({response.status_code}): {detail[:240]}"
            )

    async def load_model(self) -> None:
        # The same options as a chat turn, so the next message reuses this load.
        payload = self._payload([], None, stream=False)
        payload.pop("think", None)
        if re.fullmatch(r"\+?0*(\.0*)?(ns|us|µs|ms|s|m|h)?", str(payload["keep_alive"]).strip()):
            raise LLMError("KEEP_ALIVE is 0, so Ollama unloads the model right away. Raise it to preload.")
        await self._post_empty_chat(payload, "load")
        if not await self._loaded_models():
            raise LLMError(f"Ollama did not keep {payload['model']} in memory.")

    async def unload_model(self, model: str | None = None) -> None:
        loaded = await self._loaded_models()
        if not model:
            model = (await self.process_status()).get("model")
        target = next((name for name in loaded if _same_model(name, model)), None)
        if not target:
            return
        await self._post_empty_chat(
            {"model": target, "messages": [], "stream": False, "keep_alive": 0}, "unload"
        )
        # Ollama frees the model shortly after it answers.
        for _ in range(25):
            if target not in await self._loaded_models():
                return
            await asyncio.sleep(0.2)
        raise LLMError(f"Ollama is still using {target}. It will unload once that work finishes.")

    @property
    def _model_key(self) -> tuple[str, str]:
        return (self.base_url, self.settings.ollama_model)

    async def _think_capable(self) -> bool:
        key = self._model_key
        if key in _THINK_CAPABLE:
            return _THINK_CAPABLE[key]
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=2.0)) as client:
                response = await client.post(
                    f"{self.base_url}/api/show", json={"model": self.settings.ollama_model, "name": self.settings.ollama_model}
                )
            if response.status_code >= 400:
                return False
            capabilities = response.json().get("capabilities") or []
        except (httpx.RequestError, ValueError):
            return False
        _THINK_CAPABLE[key] = "thinking" in capabilities
        return _THINK_CAPABLE[key]

    async def thinking_allowance(self) -> int:
        if (
            self.settings.ollama_disable_think
            or not self.settings.ollama_model
            or self._model_key in _THINK_REJECTED
        ):
            return 0
        if not await self._think_capable():
            return 0
        return min(THINKING_ALLOWANCE, self.settings.num_ctx // 4)

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        allowance = await self.thinking_allowance()
        payload = self._payload(messages, tools, stream=False, allowance=allowance)
        data = await self._post_chat(payload)
        message = data.get("message") or {}
        content, thinking = parse_message(message)
        result = {
            "content": content,
            "thinking": thinking,
            "tool_calls": normalize_tool_calls(message.get("tool_calls")),
            "raw": data,
        }
        return await self._recover_if_exhausted(result, data.get("done_reason"), payload)

    async def _recover_if_exhausted(
        self, result: dict[str, Any], done_reason: str | None, payload: dict[str, Any]
    ) -> dict[str, Any]:
        """Ask once more without thinking if the model stopped after thinking."""
        if (
            result["content"]
            or result["tool_calls"]
            or not result["thinking"]
            or payload.get("think") is not True
        ):
            return result
        retry = {
            **payload,
            "stream": False,
            "think": False,
            "options": {**payload["options"], "num_predict": self.settings.num_predict},
        }
        try:
            data = await self._post_chat(retry)
        except LLMError:
            return result
        message = data.get("message") or {}
        content, extra = parse_message(message)
        why = "Thinking reached the token limit" if done_reason == "length" else "The model stopped after thinking"
        note = block("note", f"{why}, so the reply was generated again without thinking.")
        return {
            "content": content,
            "thinking": [*result["thinking"], note, *extra],
            "tool_calls": normalize_tool_calls(message.get("tool_calls")),
            "raw": data,
        }

    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        allowance = await self.thinking_allowance()
        payload = self._payload(messages, tools, stream=True, allowance=allowance)
        url = f"{self.base_url}/api/chat"
        collected = ""
        thought = ""
        tool_calls: list[dict[str, Any]] = []
        last_message: dict[str, Any] = {}
        done_reason: str | None = None
        splitter = StreamSplitter()
        try:
            async with httpx.AsyncClient(timeout=self._timeout()) as client:
                while True:
                    async with client.stream("POST", url, json=payload) as response:
                        if response.status_code >= 400:
                            body = (await response.aread()).decode("utf-8", "replace")
                            if self._drop_rejected_think(payload, response.status_code, body):
                                continue
                            raise LLMUnreachable(
                                f"Ollama chat failed ({response.status_code}): {body[:240]}"
                            )
                        async for line in response.aiter_lines():
                            if not line:
                                continue
                            try:
                                data = json.loads(line)
                            except json.JSONDecodeError:
                                continue
                            if data.get("error"):
                                raise LLMError(f"Ollama chat failed: {str(data['error'])[:240]}")
                            message = data.get("message") or {}
                            last_message.update(
                                {k: v for k, v in message.items() if v and k != "tool_calls"}
                            )
                            piece = reasoning_from(message)
                            if piece:
                                thought += piece
                                yield {"type": "thinking", "content": piece}
                            calls = normalize_tool_calls(message.get("tool_calls"))
                            if calls:
                                tool_calls.extend(calls)
                                yield {"type": "tool_calls", "tool_calls": calls}
                            token = message.get("content") or ""
                            if token:
                                collected += token
                                for kind, text in splitter.feed(token):
                                    yield {"type": kind, "content": text}
                            if data.get("done"):
                                done_reason = data.get("done_reason")
                                break
                    break
        except httpx.RequestError as exc:
            raise LLMUnreachable(UNREACHABLE.format(url=self.base_url)) from exc
        for kind, text in splitter.flush():
            yield {"type": kind, "content": text}
        full = {**last_message, "content": collected, "thinking": thought}
        content, thinking = parse_message(full)
        result = await self._recover_if_exhausted(
            {"content": content, "thinking": thinking, "tool_calls": tool_calls},
            done_reason,
            payload,
        )
        result.pop("raw", None)
        yield {"type": "done", **result}

    def _drop_rejected_think(self, payload: dict[str, Any], status: int, body: str) -> bool:
        if status != 400 or "think" not in payload:
            return False
        if "think" in body.lower():
            _THINK_REJECTED.add(self._model_key)
        payload.pop("think")
        payload["options"] = {**payload["options"], "num_predict": self.settings.num_predict}
        return True

    def _payload(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        stream: bool,
        allowance: int = 0,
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
                "num_predict": self.settings.num_predict + allowance,
                "temperature": self.settings.temperature,
            },
        }
        if tools:
            payload["tools"] = tools
        if self._model_key not in _THINK_REJECTED:
            if self.settings.ollama_disable_think:
                payload["think"] = False
            elif allowance:
                payload["think"] = True
        return payload

    async def _post_chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}/api/chat"
        try:
            async with httpx.AsyncClient(timeout=self._timeout()) as client:
                response = await client.post(url, json=payload)
                if response.status_code == 400 and self._drop_rejected_think(
                    payload, response.status_code, response.text
                ):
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
