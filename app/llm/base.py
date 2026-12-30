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
    # Whether load_model and unload_model can control the model in memory.
    can_toggle_model: bool = False

    @abstractmethod
    async def health(self) -> dict[str, Any]:
        """Return reachability and installed/loaded model info."""

    @abstractmethod
    async def list_models(self) -> list[str]:
        """Return installed or advertised model tags."""

    @abstractmethod
    async def process_status(self) -> dict[str, Any]:
        """Return loaded-model / GPU offload status."""

    async def load_model(self) -> None:
        """Load the configured model into memory without generating text."""
        raise LLMError("This provider cannot load or unload models on request.")

    async def unload_model(self, model: str | None = None) -> None:
        """Free the memory held by a loaded model. Defaults to the one in process_status."""
        raise LLMError("This provider cannot load or unload models on request.")

    @abstractmethod
    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Non-streaming chat. Returns {content, thinking, tool_calls, raw}."""

    @abstractmethod
    async def chat_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield {type: token|thinking|tool_calls|done, ...} events."""

    async def thinking_allowance(self) -> int:
        """Extra generation tokens granted for thinking on top of NUM_PREDICT."""
        return 0

    async def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        return await self.chat(messages, tools=tools)
