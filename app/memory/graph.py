"""Turn saved memories into a graph of workspaces, memories and shared topics.

Everything here is plain text matching. The model is never called, so the graph
is free to rebuild whenever the Memory page needs it.
"""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from typing import Any

from app.db import row_to_dict

MAX_MEMORIES = 200
MAX_TOPICS = 48

# Splitting on punctuation, rather than matching \w, keeps "C++" and scripts that
# use combining vowel signs in one piece.
SPLIT_RE = re.compile(r"[\s,.;:!?()\[\]{}\"“”„«»/\\|<>=*&~`^%$@…—–।]+")

STOPWORDS = frozenset(
    """
    a about above after again against all almost also always am an and any anything are around as at
    away back be became because become been before being below between both but by came can cannot come
    could day days did do does doing done down during each either else enough etc even ever every
    everything few first for from full gave get gets getting give go goes going gone good got great had
    has have having he her here hers him his how however http https if in into is it its itself just
    keep kept know known last least less let like liked likes little long lot made make makes making
    many may maybe me memory might mine more most much must my myself name named need needs never new
    next no none nor not note nothing now of off often old on once one only onto or other others our
    ours out over own per please prefer preferred prefers put quite rather really remember said same
    saw say says see seen she should since so some something soon still such take taken takes than that
    the their theirs them then there these they thing things this those though through time to today
    together told tomorrow too took tried tries try trying two under until up upon us use used user users uses using usually
    very via want wanted wants was way we well went were what when where whether which while who whom
    whose why will with within without would www yes yesterday yet you your yours com org
    big small large second third hour minute week month year daily weekly monthly
    """.split()
)


def topic_key(word: str) -> str:
    """Fold case and simple plurals, so "Projects" and "project" are one topic."""
    key = word.casefold()
    if len(key) > 4 and key.endswith("ies"):
        return key[:-3] + "y"
    if len(key) > 4 and key.endswith(("ches", "shes", "sses", "xes")):
        return key[:-2]
    if len(key) > 3 and key.endswith("s") and not key.endswith(("ss", "us", "is")):
        return key[:-1]
    return key


def _words(text: str) -> list[str]:
    out = []
    for piece in SPLIT_RE.split(text.replace("’", "'")):
        word = piece.strip("'-_#")
        if word.casefold().endswith("'s"):
            word = word[:-2]
        if not word or not word[0].isalpha() or "'" in word:
            continue
        # Two letters are only distinctive as an initialism, such as AI or PC.
        if len(word) < 2 or (len(word) == 2 and not word.isupper()):
            continue
        if word.casefold() in STOPWORDS or topic_key(word) in STOPWORDS:
            continue
        out.append(word)
    return out


def _tags(raw: str | None) -> list[str]:
    tags = (" ".join(part.strip().lstrip("#").split()) for part in re.split(r"[,;]", raw or ""))
    return [tag for tag in tags if tag]


def _topics(memories: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tags always count. Plain words count once two memories share them."""
    members: dict[str, list[int]] = defaultdict(list)
    spellings: dict[str, Counter[str]] = defaultdict(Counter)
    tagged: set[str] = set()
    for item in memories:
        tags = _tags(item["tags"])
        tagged.update(topic_key(tag) for tag in tags)
        found: dict[str, str] = {}
        for name in tags + _words(item["content"]):
            found.setdefault(topic_key(name), name)
        for key, name in found.items():
            members[key].append(int(item["id"]))
            spellings[key][name] += 1

    keys = [key for key, ids in members.items() if len(ids) > 1 or key in tagged]
    keys.sort(key=lambda key: (-len(members[key]), key not in tagged, key))
    return [
        {
            "key": key,
            "label": min(spellings[key].items(), key=lambda pair: (-pair[1], len(pair[0]), pair[0]))[0],
            "members": members[key],
        }
        for key in keys[:MAX_TOPICS]
    ]


def build_graph(conn: sqlite3.Connection, workspace: str | None = None) -> dict[str, Any]:
    """Nodes and links for one workspace plus global memories, or for everything."""
    where = "WHERE workspace_slug=? OR workspace_slug IS NULL" if workspace else ""
    params: tuple[Any, ...] = (workspace,) if workspace else ()
    total = conn.execute(f"SELECT COUNT(*) AS n FROM memories {where}", params).fetchone()["n"]
    rows = conn.execute(
        f"""
        SELECT id, workspace_slug, content, tags, pinned, created_at
        FROM memories {where} ORDER BY pinned DESC, id DESC LIMIT ?
        """,
        (*params, MAX_MEMORIES),
    ).fetchall()
    memories = [row_to_dict(row) or {} for row in rows]
    known = {row["slug"]: row for row in conn.execute("SELECT slug, name, color FROM workspaces")}

    nodes: list[dict[str, Any]] = []
    links: list[dict[str, str]] = []
    # A memory can outlive its workspace, so the slug stands in for a missing name.
    for slug in dict.fromkeys(item["workspace_slug"] for item in memories):
        row = known.get(slug)
        label = row["name"] if row else slug or "All workspaces"
        nodes.append(
            {
                "id": f"w:{slug or ''}",
                "kind": "workspace",
                "label": label,
                "color": row["color"] if row else None,
            }
        )
    for item in memories:
        slug = item["workspace_slug"]
        row = known.get(slug)
        node_id = f"m:{item['id']}"
        nodes.append(
            {
                "id": node_id,
                "kind": "memory",
                "label": item["content"],
                "color": row["color"] if row else None,
                "memory": item,
            }
        )
        links.append({"source": node_id, "target": f"w:{slug or ''}", "kind": "workspace"})
    topics = _topics(memories)
    for topic in topics:
        node_id = f"t:{topic['key']}"
        nodes.append({"id": node_id, "kind": "topic", "label": topic["label"], "color": None})
        links.extend(
            {"source": f"m:{memory_id}", "target": node_id, "kind": "topic"}
            for memory_id in topic["members"]
        )
    return {
        "nodes": nodes,
        "links": links,
        "total": total,
        "shown": len(memories),
        "topics": len(topics),
    }
