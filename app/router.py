"""Zero-ML keyword heuristic for topic-shift suggestions. No LLM calls."""

from __future__ import annotations

import re
from typing import Any

WORKSPACE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "finance": (
        "spent", "spend", "expense", "income", "salary", "budget", "rupee", "rupees",
        "inr", "paid", "payment", "cost", "invoice", "saving", "savings", "money",
        "purchase", "bought", "price", "rent", "emi", "tax", "refund", "wallet",
    ),
    "health": (
        "meal", "lunch", "dinner", "breakfast", "water", "hydrat", "sleep", "slept",
        "workout", "calorie", "calories", "protein", "steps", "weight", "medicine",
        "habit", "walk", "run", "yoga", "kcal",
    ),
    "philosophy": (
        "philosophy", "ethics", "stoic", "stoicism", "consciousness", "virtue",
        "existence", "meaning of", "metaphys", "epistem", "reading notes",
    ),
    "plans": (
        "goal", "milestone", "brainstorm", "roadmap", "someday", "idea inbox",
        "next quarter", "plan for", "project idea",
    ),
    "general": (
        "hello", "thanks", "weather", "remind me",
    ),
}

SCHEDULER_HINTS = (
    "remind me", "reminder", "tomorrow at", "today at", "snooze", "alarm",
)

TOKEN_RE = re.compile(r"[a-z0-9']+")


def _score(text: str, keywords: tuple[str, ...]) -> tuple[int, list[str]]:
    hits: list[str] = []
    score = 0
    for word in keywords:
        if word in text:
            hits.append(word)
            score += 2 if " " in word else 1
    return score, hits


def suggest_workspace(
    message: str,
    active_workspace: str,
    active_packs: list[str] | None = None,
) -> dict[str, Any] | None:
    text = (message or "").strip().lower()
    if not text or text.startswith("/"):
        return None

    packs = set(active_packs or [])
    if any(hint in text for hint in SCHEDULER_HINTS) and "scheduler" in packs:
        # Reminders can be handled in the current workspace.
        reminder_only = not any(
            key in text for key in ("spent", "lunch", "calorie", "budget", "salary")
        )
        if reminder_only:
            return None

    scores: dict[str, int] = {}
    reasons: dict[str, list[str]] = {}
    for slug, keywords in WORKSPACE_KEYWORDS.items():
        score, hits = _score(text, keywords)
        scores[slug] = score
        reasons[slug] = hits

    # Numeric money cue: "spent 300" / "paid 1,200"
    if re.search(r"\b(spent|paid|cost|bought)\b.{0,12}\d", text):
        scores["finance"] = scores.get("finance", 0) + 2
        reasons.setdefault("finance", []).append("amount")

    active_score = scores.get(active_workspace, 0)
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    best_slug, best_score = ranked[0]
    if best_slug == active_workspace:
        return None
    if best_score < 2:
        return None
    if best_score < active_score + 2:
        return None

    confidence = min(0.95, 0.45 + 0.12 * best_score)
    hit_text = ", ".join(reasons.get(best_slug) or []) or "topic keywords"
    return {
        "suggested_workspace": best_slug,
        "confidence": round(confidence, 2),
        "reason": f"Matched {hit_text}",
    }
