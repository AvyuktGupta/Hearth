"""Web search tool. Available in every workspace while ENABLE_WEB_SEARCH is on."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.tools.registry import tool
from app.web_search import MAX_QUERY, run_search


class WebSearchArgs(BaseModel):
    query: str = Field(..., min_length=1, max_length=MAX_QUERY, description="What to look up online")


@tool(
    name="web_search",
    description=(
        "Search the internet for facts about the world: history, quotes, fact checks, news, prices, "
        "releases, people, products, or anything you are unsure about."
    ),
    pack="web",
    args_model=WebSearchArgs,
    priority=10,
)
def web_search(args: WebSearchArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    return run_search(args.query, ctx.get("web_first_number", 1))
