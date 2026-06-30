"""Real-time collaboration WebSocket endpoint (Year 2).

# ponytail: stub for Year 2
Foundation for real-time deal collaboration. Provides a WebSocket endpoint
at ``/ws/deal/{deal_id}`` and a connection manager that tracks connected
users per deal.
"""

from __future__ import annotations

import logging
from collections import defaultdict

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

log = logging.getLogger("fany_portal.ws")


class ConnectionManager:
    """Track WebSocket connections per deal.

    # ponytail: stub for Year 2
    Production will add presence broadcasting, cursor sync, and
    conflict resolution.
    """

    def __init__(self) -> None:
        self._connections: dict[str, list[WebSocket]] = defaultdict(list)

    async def connect(self, deal_id: str, websocket: WebSocket) -> None:
        """Accept and register a WebSocket connection for a deal."""
        await websocket.accept()
        self._connections[deal_id].append(websocket)
        log.info("ws connect: deal=%s total=%d", deal_id, len(self._connections[deal_id]))

    def disconnect(self, deal_id: str, websocket: WebSocket) -> None:
        """Remove a WebSocket connection from the deal's pool."""
        conns = self._connections[deal_id]
        if websocket in conns:
            conns.remove(websocket)
        log.info("ws disconnect: deal=%s remaining=%d", deal_id, len(conns))

    async def broadcast(self, deal_id: str, message: str) -> None:
        """Broadcast a message to all connections for a deal."""
        for ws in self._connections.get(deal_id, []):
            await ws.send_text(message)

    def connected_count(self, deal_id: str) -> int:
        """Return the number of active connections for a deal."""
        return len(self._connections.get(deal_id, []))


manager = ConnectionManager()


def mount_ws(app: FastAPI) -> None:
    """Mount the WebSocket endpoint on a FastAPI app.

    # ponytail: stub for Year 2
    Call this from the portal app factory to wire the real-time surface.
    """

    @app.websocket("/ws/deal/{deal_id}")
    async def deal_ws(websocket: WebSocket, deal_id: str) -> None:
        """WebSocket endpoint for real-time deal collaboration."""
        await manager.connect(deal_id, websocket)
        try:
            while True:
                data = await websocket.receive_text()
                await manager.broadcast(deal_id, data)
        except WebSocketDisconnect:
            manager.disconnect(deal_id, websocket)


__all__ = ["ConnectionManager", "manager", "mount_ws"]
