"""SSE fan-out plus optional Windows toast notifications."""

from __future__ import annotations

import asyncio
from typing import Any

try:
    from winotify import Notification
except ImportError:  # pragma: no cover - optional Windows dependency
    Notification = None  # type: ignore[misc, assignment]


class Notifier:
    def __init__(self) -> None:
        self._subscribers: list[asyncio.Queue[dict[str, Any]]] = []

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=32)
        self._subscribers.append(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        if queue in self._subscribers:
            self._subscribers.remove(queue)

    async def publish(self, event: dict[str, Any]) -> None:
        stale: list[asyncio.Queue[dict[str, Any]]] = []
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                stale.append(queue)
        for queue in stale:
            self.unsubscribe(queue)
        self._windows_toast(event)

    def _windows_toast(self, event: dict[str, Any]) -> None:
        if Notification is None:
            return
        if event.get("type") != "reminder":
            return
        try:
            toast = Notification(
                app_id="Local Assistant",
                title=str(event.get("title") or "Reminder"),
                msg=str(event.get("body") or event.get("due_at") or ""),
            )
            toast.show()
        except Exception:
            return


notifier = Notifier()
