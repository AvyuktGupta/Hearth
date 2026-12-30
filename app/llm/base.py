"""Provider interface so the chat loop never talks to a specific backend."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any


class LLMError(Exception):
    """Base error for provider failures."""


class LLMUnreachable(LLMError):
    """The configured model server could not be reached."""


class LLMNotConfigured(LLMError):
    """No model tag has been selected yet."""


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def health(self) -> dict[str, Any]:
        """Return reachability and installed/loaded model info."""

    @abstractmethod
    async def list_models(self) -> list[str]:
        """Return installed or advertised model tags."""

    @abstractmethod
    async def process_status(self) -> dict[str, Any]:
        """Return loaded-model / GPU offload status."""

    @abstractmethod
    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Non-streaming chat. Returns {content, tool_calls, raw}."""

    @abstractmethod
    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield {type: token|tool_calls|done, ...} events."""

    async def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        return await self.chat(messages, tools=tools)
