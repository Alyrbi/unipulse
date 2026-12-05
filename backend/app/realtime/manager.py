"""In-process registry of live draft-channel connections.

One FastAPI process holds every connection, which is enough for the first
release (Redis pub/sub for several processes is deferred). Two safeguards keep
live messages inside the access rules:

1. **Kick on revocation** - REST handlers that remove access (co-editor
   removed, account suspended, draft deleted) call :meth:`kick_user` /
   :meth:`close_room`, which closes the affected sockets with code 4403.
2. **Re-check before sending** - every broadcast first asks the database who
   may still access the draft and closes any socket that is no longer
   allowed, so a missed kick still cannot leak a message.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from fastapi import WebSocket
from starlette.concurrency import run_in_threadpool
from starlette.websockets import WebSocketState

logger = logging.getLogger("unipulse.realtime")

CLOSE_UNAUTHENTICATED = 4401
CLOSE_FORBIDDEN = 4403
CLOSE_GONE = 4404


@dataclass(eq=False)
class Connection:
    """One open socket of one user in one draft room."""

    websocket: WebSocket
    user_id: str
    user_name: str
    draft_id: str
    conn_id: str = field(default_factory=lambda: uuid4().hex)
    editing: str | None = None


AccessCheck = Callable[[str], set[str]]
"""Returns the ids of users currently allowed in a draft room."""


class DraftRoomManager:
    """Tracks connections per draft and delivers messages to them."""

    def __init__(self) -> None:
        self.rooms: dict[str, dict[str, Connection]] = {}
        self.loop: asyncio.AbstractEventLoop | None = None
        self.access_check: AccessCheck | None = None

    # -- membership of rooms -------------------------------------------------

    def add(self, conn: Connection) -> None:
        """Register a connection that has passed authentication."""
        self.loop = asyncio.get_running_loop()
        self.rooms.setdefault(conn.draft_id, {})[conn.conn_id] = conn

    def remove(self, conn: Connection) -> None:
        """Forget a connection (idempotent)."""
        room = self.rooms.get(conn.draft_id, {})
        room.pop(conn.conn_id, None)
        if not room:
            self.rooms.pop(conn.draft_id, None)

    def presence(self, draft_id: str) -> list[dict[str, Any]]:
        """Distinct users in a room and the field each is editing."""
        users: dict[str, dict[str, Any]] = {}
        for conn in self.rooms.get(draft_id, {}).values():
            entry = users.setdefault(
                conn.user_id, {"id": conn.user_id, "name": conn.user_name, "editing": None}
            )
            entry["editing"] = entry["editing"] or conn.editing
        return list(users.values())

    # -- sending -------------------------------------------------------------

    async def send(self, conn: Connection, message: dict[str, Any]) -> None:
        """Send to one connection, dropping it if the socket is already gone."""
        try:
            await conn.websocket.send_json(message)
        except Exception:  # noqa: BLE001 - a dead socket must not break a broadcast
            self.remove(conn)

    async def close(self, conn: Connection, code: int, reason: str) -> None:
        """Tell the client why, then close the socket with ``code``."""
        self.remove(conn)
        if conn.websocket.application_state == WebSocketState.CONNECTED:
            try:
                await conn.websocket.send_json(
                    {"type": "error", "code": "ACCESS_REVOKED", "message": reason}
                )
                await conn.websocket.close(code=code, reason=reason)
            except Exception:  # noqa: BLE001 - the client may already be gone
                logger.debug("Socket for %s was already closed", conn.user_id)

    async def broadcast(
        self, draft_id: str, message: dict[str, Any], exclude: Connection | None = None
    ) -> None:
        """Send ``message`` to every *still authorised* connection in a room."""
        room = list(self.rooms.get(draft_id, {}).values())
        if not room:
            return
        allowed = (
            await run_in_threadpool(self.access_check, draft_id) if self.access_check else None
        )
        for conn in room:
            if allowed is not None and conn.user_id not in allowed:
                await self.close(conn, CLOSE_FORBIDDEN, "You no longer have access to this draft.")
                continue
            if conn is not exclude:
                await self.send(conn, message)

    async def broadcast_presence(self, draft_id: str) -> None:
        """Send the current presence list to everyone in a room."""
        await self.broadcast(draft_id, {"type": "presence", "users": self.presence(draft_id)})

    # -- revocation, callable from sync REST handlers ------------------------

    async def _kick_user(self, user_id: str, draft_id: str | None, reason: str) -> None:
        affected = set()
        for room_id, room in list(self.rooms.items()):
            if draft_id is not None and room_id != draft_id:
                continue
            for conn in list(room.values()):
                if conn.user_id == user_id:
                    await self.close(conn, CLOSE_FORBIDDEN, reason)
                    affected.add(room_id)
        for room_id in affected:
            await self.broadcast_presence(room_id)

    async def _close_room(self, draft_id: str, message: dict[str, Any], code: int) -> None:
        for conn in list(self.rooms.get(draft_id, {}).values()):
            await self.send(conn, message)
            await self.close(conn, code, message.get("message", "Closed."))

    def _schedule(self, coro) -> None:
        # REST handlers run in a worker thread; hand the work to the loop that
        # owns the sockets. Fire-and-forget: the re-check in broadcast() is
        # the backstop if this ever fails.
        if self.loop is None or self.loop.is_closed():
            coro.close()
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            self.loop.create_task(coro)
        else:
            asyncio.run_coroutine_threadsafe(coro, self.loop)

    def kick_user(self, user_id: str, reason: str, draft_id: str | None = None) -> None:
        """Disconnect a user from one draft room, or from all rooms."""
        self._schedule(self._kick_user(user_id, draft_id, reason))

    def notify(self, draft_id: str, message: dict[str, Any]) -> None:
        """Broadcast from synchronous code (e.g. a REST edit)."""
        if draft_id in self.rooms:
            self._schedule(self.broadcast(draft_id, message))

    def close_room(self, draft_id: str, message: dict[str, Any], code: int = CLOSE_GONE) -> None:
        """Send a final message to a room and close all of its sockets."""
        if draft_id in self.rooms:
            self._schedule(self._close_room(draft_id, message, code))


manager = DraftRoomManager()
