"""Optional web search plug-in. Disabled unless ENABLE_WEB_SEARCH=true.

This module never performs network I/O while the flag is false. A future
implementation can call a user-provided search endpoint from here without
changing the registry or workspace packs.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.config import get_settings
from app.tools.registry import tool


class WebSearchArgs(BaseModel):
    query: str = Field(..., min_length=1, max_length=200)


@tool(
    name="web_search",
    description="Search the web. Available only when web search is enabled in settings.",
    pack="web",
    args_model=WebSearchArgs,
    priority=10,
)
def web_search(args: WebSearchArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    if not get_settings().enable_web_search:
        return {
            "status": "error",
            "error": "Web search is disabled. Set ENABLE_WEB_SEARCH=true to enable the plug-in.",
        }
    return {
        "status": "error",
        "error": "Web search is enabled but no provider is configured in this offline build.",
        "query": args.query,
    }
