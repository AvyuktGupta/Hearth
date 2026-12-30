"""Disabled semantic search hook for a future GPU embedding upgrade.

When VRAM allows a second model, point SEMANTIC_SEARCH_ENABLED=true and replace
DisabledSemanticIndex with an implementation that:

1. Calls a local Ollama GPU embedding endpoint, for example:
     POST {OLLAMA_BASE_URL}/api/embeddings
     {"model": "<embed-tag>", "prompt": text}
   Keep the embedding model on the same dedicated GPU, or run it only after the
   chat model is unloaded. Never add CPU embedding packages.
2. Stores vectors in a small local table or sidecar file under data/.
3. Returns the same dict shape as fts_store.search_memories so context_builder
   can merge keyword hits with semantic hits.

Until then, get_semantic_index() always returns DisabledSemanticIndex, whose
search() is a no-op that yields [].
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from app.config import get_settings


@runtime_checkable
class SemanticIndex(Protocol):
    def index(self, memory_id: int, text: str, workspace: str | None) -> None: ...

    def search(
        self, query: str, workspace: str | None, limit: int = 5
    ) -> list[dict[str, Any]]: ...


class DisabledSemanticIndex:
    """No-op index used while SEMANTIC_SEARCH_ENABLED=false."""

    def index(self, memory_id: int, text: str, workspace: str | None) -> None:
        return None

    def search(
        self, query: str, workspace: str | None, limit: int = 5
    ) -> list[dict[str, Any]]:
        return []


_INDEX: SemanticIndex = DisabledSemanticIndex()


def get_semantic_index() -> SemanticIndex:
    settings = get_settings()
    if not settings.semantic_search_enabled:
        return DisabledSemanticIndex()
    # Future GPU embedding implementation plugs in here.
    return _INDEX
