"""PROFILE.md, workspaces/<slug>.md, and daily/YYYY-MM-DD.md helpers."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from app.config import SLUG_RE_PATTERN, memory_dir

SLUG_RE = re.compile(SLUG_RE_PATTERN)

PROFILE_TEMPLATE = """# Profile

## Name


## Preferences


## Goals


## Notes

"""


class PathTraversalError(ValueError):
    """Raised when a slug or memory filename is not allowlisted."""


def validate_slug(slug: str) -> str:
    if not isinstance(slug, str) or not SLUG_RE.fullmatch(slug):
        raise PathTraversalError("invalid workspace slug")
    return slug


def ensure_layout() -> None:
    root = memory_dir()
    root.mkdir(parents=True, exist_ok=True)
    (root / "workspaces").mkdir(parents=True, exist_ok=True)
    (root / "daily").mkdir(parents=True, exist_ok=True)
    profile = root / "PROFILE.md"
    if not profile.exists():
        profile.write_text(PROFILE_TEMPLATE, encoding="utf-8")


def workspace_path(slug: str) -> Path:
    validate_slug(slug)
    ensure_layout()
    path = memory_dir() / "workspaces" / f"{slug}.md"
    resolved = path.resolve()
    root = (memory_dir() / "workspaces").resolve()
    if root not in resolved.parents and resolved != root:
        raise PathTraversalError("path escapes memory store")
    if not path.exists():
        path.write_text(f"# {slug}\n\n", encoding="utf-8")
    return path


def profile_path() -> Path:
    ensure_layout()
    return memory_dir() / "PROFILE.md"


def daily_path(day: str | None = None) -> Path:
    ensure_layout()
    stamp = day or datetime.now().date().isoformat()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", stamp):
        raise PathTraversalError("invalid daily stamp")
    return memory_dir() / "daily" / f"{stamp}.md"


def read_profile() -> str:
    return profile_path().read_text(encoding="utf-8")


def write_profile(text: str) -> None:
    profile_path().write_text(text, encoding="utf-8")


def read_workspace(slug: str) -> str:
    return workspace_path(slug).read_text(encoding="utf-8")


def write_workspace(slug: str, text: str) -> None:
    workspace_path(slug).write_text(text, encoding="utf-8")


def append_workspace_note(slug: str, text: str) -> None:
    path = workspace_path(slug)
    stamp = datetime.now().strftime("%H:%M")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"- {stamp} {text.strip()}\n")


def append_daily(kind: str, workspace: str | None, text: str) -> None:
    path = daily_path()
    if not path.exists():
        path.write_text(f"# {path.stem}\n\n", encoding="utf-8")
    stamp = datetime.now().strftime("%H:%M")
    label = workspace or "global"
    line = f"- {stamp} [{label}] {kind}: {text.strip()}\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line)


def resolve_memory_file(name: str) -> Path:
    """Allow only PROFILE.md or a valid workspace markdown file."""
    ensure_layout()
    raw = (name or "").strip().replace("\\", "/")
    if raw in {"PROFILE.md", "profile.md"}:
        return profile_path()
    if raw.startswith("workspaces/") and raw.endswith(".md"):
        slug = raw[len("workspaces/") : -3]
        return workspace_path(slug)
    if raw.endswith(".md"):
        slug = raw[:-3]
        if SLUG_RE.fullmatch(slug):
            return workspace_path(slug)
    raise PathTraversalError("memory file is not allowlisted")


def trim_snippet(text: str, max_tokens: int) -> str:
    """Trim markdown at line boundaries to an approximate token budget."""
    if not text:
        return ""
    budget_chars = max(32, max_tokens * 4)
    if len(text) <= budget_chars:
        return text.strip()
    lines = text.splitlines()
    kept: list[str] = []
    used = 0
    for line in lines:
        extra = len(line) + 1
        if kept and used + extra > budget_chars:
            break
        kept.append(line)
        used += extra
    snippet = "\n".join(kept).strip()
    if len(snippet) > budget_chars:
        snippet = snippet[:budget_chars].rsplit(" ", 1)[0]
    return snippet
