"""Separate a model's thinking and other side output from its final reply.

Each captured block is {"kind": "thinking" | "interim" | "other" | "note",
"text": str} with an optional "label".
"""

from __future__ import annotations

import re
from typing import Any

# (open, close) marker pairs used by common reasoning models.
TAG_PAIRS: tuple[tuple[str, str], ...] = (
    ("<think>", "</think>"),
    ("<thinking>", "</thinking>"),
    ("<thought>", "</thought>"),
    ("<reasoning>", "</reasoning>"),
    ("<|think|>", "<|/think|>"),
    ("[THINK]", "[/THINK]"),
    ("<|channel>thought", "<channel|>"),
    ("<|channel|>analysis<|message|>", "<|end|>"),
)
# Markers that may precede a harmony analysis block or follow it.
_LEADING_NOISE = ("<|start|>assistant",)
_FINAL_PREFIXES = (
    "<|start|>assistant<|channel|>final<|message|>",
    "<|channel|>final<|message|>",
)
_FINAL_SUFFIXES = ("<|return|>", "<|end|>")

# Tags whose closing marker can appear without an opener (the chat template
# supplies the opener) and whose blocks can appear mid-reply.
_STRICT_TAGS = ("think", "thinking")
_MID_BLOCK_RE = re.compile(r"<(think|thinking)>(.*?)</\1>", re.DOTALL | re.IGNORECASE)
_ORPHAN_CLOSE_RE = re.compile(r"</(think|thinking)>", re.IGNORECASE)

REASONING_FIELDS = ("thinking", "reasoning_content", "reasoning", "reasoning_text", "thought", "thoughts")
_DETAIL_FIELDS = ("reasoning_details",)
_IGNORED_FIELDS = {
    "role", "content", "tool_calls", "tool_call_id", "tool_name", "tool_calls_id",
    "function_call", "images", "audio", "annotations", "name", "id", "type", "index",
    "model", "refusal", "encrypted_content", "reasoning_signature", "signature",
    "provider_specific_fields", "finish_reason", "stop_reason", "phase", "channel",
    *REASONING_FIELDS, *_DETAIL_FIELDS,
}


def block(kind: str, text: str, label: str | None = None) -> dict[str, str]:
    item = {"kind": kind, "text": text}
    if label:
        item["label"] = label
    return item


def _find(text: str, marker: str, start: int = 0) -> int:
    match = re.compile(re.escape(marker), re.IGNORECASE).search(text, start)
    return match.start() if match else -1


def _startswith(text: str, marker: str) -> bool:
    return text[: len(marker)].lower() == marker.lower()


def _inside_code(text: str, pos: int) -> bool:
    before = text[:pos]
    if before.count("```") % 2 == 1:
        return True
    line = before[before.rfind("\n") + 1 :]
    return line.replace("```", "").count("`") % 2 == 1


def split_thinking(text: str) -> tuple[str, str]:
    """Return (reply, thinking) for text that may contain tagged thinking."""
    if not text:
        return "", ""
    thoughts: list[str] = []
    rest = text.strip()
    harmony = False

    while rest:
        probe = rest
        for noise in _LEADING_NOISE:
            if _startswith(probe, noise):
                probe = probe[len(noise) :].lstrip()
        pair = next(((o, c) for o, c in TAG_PAIRS if _startswith(probe, o)), None)
        if pair is None:
            break
        opener, closer = pair
        harmony = harmony or "analysis" in opener
        body_start = len(opener)
        end = _find(probe, closer, body_start)
        if end < 0:
            # Truncated before the model finished thinking.
            thoughts.append(probe[body_start:])
            rest = ""
            break
        thoughts.append(probe[body_start:end])
        rest = probe[end + len(closer) :].strip()

    if harmony:
        for prefix in _FINAL_PREFIXES:
            if _startswith(rest, prefix):
                rest = rest[len(prefix) :].strip()
                break
        for suffix in _FINAL_SUFFIXES:
            if rest.endswith(suffix):
                rest = rest[: -len(suffix)].strip()

    if not thoughts:
        close = _ORPHAN_CLOSE_RE.search(rest)
        if close and not _inside_code(rest, close.start()):
            head = rest[: close.start()]
            if not any(_find(head, f"<{tag}>") >= 0 for tag in _STRICT_TAGS):
                thoughts.append(head)
                rest = rest[close.end() :].strip()

    source = rest

    def _take(match: re.Match[str]) -> str:
        if _inside_code(source, match.start()):
            return match.group(0)
        thoughts.append(match.group(2))
        return ""

    rest = _MID_BLOCK_RE.sub(_take, source)
    return rest.strip(), "\n\n".join(t.strip() for t in thoughts if t.strip())


def _text_of(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n\n".join(t for t in (_text_of(v) for v in value) if t)
    if isinstance(value, dict):
        if "encrypted" in str(value.get("type") or "") or "redacted" in str(value.get("type") or ""):
            return ""
        for key in ("thinking", "text", "summary", "content", "reasoning"):
            found = _text_of(value.get(key))
            if found:
                return found
    return ""


def reasoning_from(message: dict[str, Any]) -> str:
    """Read the separate reasoning field, whichever name the server uses."""
    for key in (*REASONING_FIELDS, *_DETAIL_FIELDS):
        found = _text_of(message.get(key))
        if found:  # keep whitespace-only chunks while streaming
            return found
    return ""


def _split_content(content: Any) -> tuple[str, str]:
    if isinstance(content, str):
        return content, ""
    if not isinstance(content, list):
        return "", ""
    reply: list[str] = []
    thoughts: list[str] = []
    for part in content:
        if isinstance(part, str):
            reply.append(part)
            continue
        if not isinstance(part, dict):
            continue
        kind = str(part.get("type") or "").lower()
        if any(word in kind for word in ("think", "reason", "thought")):
            thoughts.append(_text_of(part))
        elif isinstance(part.get("text"), str):
            reply.append(part["text"])
    return "".join(reply), "\n\n".join(t for t in thoughts if t)


def _other_output(message: dict[str, Any]) -> list[dict[str, str]]:
    extras = []
    for key, value in message.items():
        if key in _IGNORED_FIELDS or not isinstance(value, str):
            continue
        text = value.strip()
        # Single tokens are usually ids or flags; keep prose-like output only.
        if text and any(ch.isspace() for ch in text):
            extras.append(block("other", text, str(key)))
    return extras


def parse_message(message: dict[str, Any]) -> tuple[str, list[dict[str, str]]]:
    """Split a provider message into (final reply, side-output blocks)."""
    raw_content, part_thoughts = _split_content(message.get("content"))
    content, tagged = split_thinking(raw_content)
    thoughts: list[str] = []
    for piece in (reasoning_from(message), part_thoughts, tagged):
        piece = piece.strip()
        if piece and piece not in thoughts:
            thoughts.append(piece)
    blocks = [block("thinking", "\n\n".join(thoughts))] if thoughts else []
    blocks.extend(_other_output(message))

    refusal = message.get("refusal")
    if isinstance(refusal, str) and refusal.strip():
        if content:
            blocks.append(block("other", refusal.strip(), "refusal"))
        else:
            content = refusal.strip()
    return content, blocks


class StreamSplitter:
    """Route a leading tagged thinking block to live thinking events.

    Only used for display while streaming; parse_message() decides the result.
    """

    def __init__(self) -> None:
        self._buffer = ""
        self._closer: str | None = None
        self._state = "start"

    def feed(self, chunk: str) -> list[tuple[str, str]]:
        if self._state == "reply":
            return [("token", chunk)]
        self._buffer += chunk
        out: list[tuple[str, str]] = []
        if self._state == "start":
            probe = self._buffer.lstrip()
            pair = next(((o, c) for o, c in TAG_PAIRS if _startswith(probe, o)), None)
            if pair is None:
                if any(o.lower().startswith(probe.lower()) for o, _ in TAG_PAIRS):
                    return out
                self._state = "reply"
                out.append(("token", self._buffer))
                self._buffer = ""
                return out
            self._buffer = probe[len(pair[0]) :]
            self._closer = pair[1]
            self._state = "thinking"

        closer = self._closer or ""
        end = _find(self._buffer, closer)
        if end >= 0:
            if end:
                out.append(("thinking", self._buffer[:end]))
            tail = self._buffer[end + len(closer) :]
            self._buffer = ""
            self._state = "reply"
            if tail:
                out.append(("token", tail))
            return out
        safe = len(self._buffer) - (len(closer) - 1)
        if safe > 0:
            out.append(("thinking", self._buffer[:safe]))
            self._buffer = self._buffer[safe:]
        return out

    def flush(self) -> list[tuple[str, str]]:
        rest, self._buffer = self._buffer, ""
        if not rest:
            return []
        return [("thinking" if self._state == "thinking" else "token", rest)]
