"""Asyncio-safe WebSocket hub for the ``/ws/market`` fan-out protocol."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from starlette.websockets import WebSocket

from core.contracts import WsServerMessage


class MarketWebSocketHub:
    """Manage ``/ws/market`` connections with per-channel subscription dedup.

    Multiple browser tabs subscribing to the same channel share one hub entry
    (``channel -> set[WebSocket]``), so data feeds can inspect
    :meth:`active_channels` and subscribe upstream only once per unique symbol.
    """

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self._channels: dict[str, set[WebSocket]] = {}
        self._client_channels: dict[WebSocket, set[str]] = {}
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # Connection / subscription lifecycle
    # ------------------------------------------------------------------

    async def connect(self, websocket: WebSocket) -> None:
        """Accept the WebSocket handshake and register the connection."""
        await websocket.accept()
        async with self._lock:
            self._connections.add(websocket)
            self._client_channels.setdefault(websocket, set())

    async def disconnect(self, websocket: WebSocket) -> None:
        """Remove a connection and all of its subscriptions gracefully."""
        async with self._lock:
            self._discard_unlocked(websocket)

    def _discard_unlocked(self, websocket: WebSocket) -> None:
        channels = self._client_channels.pop(websocket, set())
        for channel in channels:
            subscribers = self._channels.get(channel)
            if subscribers is not None:
                subscribers.discard(websocket)
                if not subscribers:
                    self._channels.pop(channel, None)
        self._connections.discard(websocket)

    async def subscribe(self, websocket: WebSocket, channels: Iterable[str]) -> None:
        """Subscribe a connection to channels (duplicates are idempotent)."""
        async with self._lock:
            if websocket not in self._connections:
                return
            client_channels = self._client_channels.setdefault(websocket, set())
            for channel in channels:
                client_channels.add(channel)
                self._channels.setdefault(channel, set()).add(websocket)

    async def unsubscribe(self, websocket: WebSocket, channels: Iterable[str]) -> None:
        """Remove a connection from channels; unknown channels are ignored."""
        async with self._lock:
            client_channels = self._client_channels.get(websocket)
            if client_channels is None:
                return
            for channel in channels:
                client_channels.discard(channel)
                subscribers = self._channels.get(channel)
                if subscribers is not None:
                    subscribers.discard(websocket)
                    if not subscribers:
                        self._channels.pop(channel, None)

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    def active_channels(self) -> set[str]:
        """Return the set of unique channels with at least one subscriber."""
        return {
            channel
            for channel, subscribers in list(self._channels.items())
            if subscribers
        }

    def subscriber_count(self, channel: str) -> int:
        """Return how many live connections subscribe to ``channel``."""
        return len(self._channels.get(channel, ()))

    def connection_count(self) -> int:
        """Return the number of registered WebSocket connections."""
        return len(self._connections)

    # ------------------------------------------------------------------
    # Fan-out
    # ------------------------------------------------------------------

    async def broadcast(
        self,
        channel: str,
        payload: dict[str, Any],
        op: str = "tick",
    ) -> int:
        """Broadcast a server frame to subscribed sockets; returns delivery count.

        Dead sockets discovered during send are cleaned up automatically.
        """
        frame = WsServerMessage(op=op, channel=channel, payload=payload).to_frame()  # type: ignore[arg-type]
        async with self._lock:
            recipients = list(self._channels.get(channel, ()))

        delivered = 0
        dead: list[WebSocket] = []
        for websocket in recipients:
            try:
                await websocket.send_text(frame)
                delivered += 1
            except Exception:
                dead.append(websocket)

        for websocket in dead:
            await self.disconnect(websocket)
        return delivered

    async def shutdown(self) -> None:
        """Close all active WebSockets and clear hub state on app shutdown."""
        async with self._lock:
            connections = list(self._connections)
        for websocket in connections:
            try:
                await websocket.close(code=1001)
            except Exception:
                pass
        async with self._lock:
            self._connections.clear()
            self._channels.clear()
            self._client_channels.clear()
