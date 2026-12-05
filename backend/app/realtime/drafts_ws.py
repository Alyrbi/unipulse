"""WebSocket channel ``/ws/drafts/{draft_id}`` for live co-editing.

Protocol (JSON messages; full catalogue in docs/websocket.md):

client -> server
    ``{"type": "auth", "token": "<jwt>"}``            must be the first message
    ``{"type": "update", "field": "title"|"body"|"details", "base_version": n,
    "value": ..., "client_msg_id": "..."}``
    ``{"type": "focus", "field": "title"|"body"|"details"|null}``
    ``{"type": "ping"}``

server -> client
    ``snapshot``  full draft + presence, sent after auth and after every reconnect
    ``ack``       your update was saved (new version, sanitised value)
    ``updated``   someone else's update was saved
    ``conflict``  your update was based on an old version (current value included)
    ``presence``  who is connected and which field each is editing
    ``published`` / ``deleted``  the draft closed; the socket closes after this
    ``error``     invalid message, validation failure or save failure

Close codes: 4401 not authenticated, 4403 not allowed (never joined, or access
revoked while connected), 4404 draft closed. The token travels in the first
message rather than the URL so it does not end up in server or proxy logs.
"""

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.db import SessionLocal
from app.deps import user_from_token
from app.errors import AppError
from app.models import Draft, DraftCoeditor, User
from app.realtime.manager import (
    CLOSE_FORBIDDEN,
    CLOSE_UNAUTHENTICATED,
    Connection,
    manager,
)
from app.schemas import DraftFieldUpdate
from app.services import drafts as draft_service

logger = logging.getLogger("unipulse.realtime")
router = APIRouter()

AUTH_TIMEOUT_SECONDS = 5.0


def allowed_user_ids(draft_id: str) -> set[str]:
    """Ids of users who may currently be in a draft room (not suspended)."""
    with SessionLocal() as db:
        draft = db.get(Draft, draft_id)
        if draft is None:
            return set()
        ids = {draft.author_id} | set(
            db.scalars(select(DraftCoeditor.user_id).where(DraftCoeditor.draft_id == draft_id))
        )
        active = db.scalars(select(User.id).where(User.id.in_(ids), User.is_suspended.is_(False)))
        return set(active)


manager.access_check = allowed_user_ids


def _authenticate(token: str, draft_id: str) -> tuple[str, str, int, dict[str, Any]]:
    """Check token and draft access; return user id, name, token version, snapshot."""
    with SessionLocal() as db:
        user = user_from_token(db, token)
        draft = draft_service.get_accessible_draft(db, user, draft_id)
        snapshot = draft_service.serialize_draft(db, user, draft).model_dump(mode="json")
        return user.id, user.name, user.token_version, snapshot


def _apply(user_id: str, token_version: int, draft_id: str, change: DraftFieldUpdate):
    """Re-validate the user, then apply one versioned update."""
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user is None or user.is_suspended:
            raise AppError(403, "ACCOUNT_SUSPENDED", "This account is suspended.")
        if user.token_version != token_version:
            raise AppError(401, "UNAUTHORIZED", "Your session has ended.")
        return draft_service.apply_update(db, user, draft_id, change)


async def _reject(websocket: WebSocket, code: int, error_code: str, message: str) -> None:
    await websocket.send_json({"type": "error", "code": error_code, "message": message})
    await websocket.close(code=code, reason=message)


@router.websocket("/ws/drafts/{draft_id}")
async def draft_channel(websocket: WebSocket, draft_id: str) -> None:
    """Live collaboration channel for one draft (see module docstring)."""
    await websocket.accept()
    try:
        first = await asyncio.wait_for(websocket.receive_json(), AUTH_TIMEOUT_SECONDS)
    except (TimeoutError, WebSocketDisconnect, ValueError):
        await _reject(
            websocket, CLOSE_UNAUTHENTICATED, "UNAUTHORIZED", "Send an auth message first."
        )
        return
    token = first.get("token") if isinstance(first, dict) else None
    if not isinstance(first, dict) or first.get("type") != "auth" or not isinstance(token, str):
        await _reject(
            websocket, CLOSE_UNAUTHENTICATED, "UNAUTHORIZED", "Send an auth message first."
        )
        return
    try:
        user_id, user_name, token_version, snapshot = await run_in_threadpool(
            _authenticate, token, draft_id
        )
    except AppError as exc:
        if exc.status_code == 401:
            await _reject(websocket, CLOSE_UNAUTHENTICATED, exc.error_code, exc.message)
        else:
            # Suspended, or not an editor, or no such draft: one answer for all.
            await _reject(websocket, CLOSE_FORBIDDEN, "FORBIDDEN", "You cannot join this draft.")
        return

    conn = Connection(websocket, user_id, user_name, draft_id)
    manager.add(conn)
    try:
        await manager.send(
            conn, {"type": "snapshot", "draft": snapshot, "presence": manager.presence(draft_id)}
        )
        await manager.broadcast_presence(draft_id)
        while True:
            message = await websocket.receive_json()
            if conn.conn_id not in manager.rooms.get(draft_id, {}):
                break  # kicked while we were waiting
            await _handle(conn, token_version, message)
    except (WebSocketDisconnect, ValueError, RuntimeError):
        pass
    finally:
        manager.remove(conn)
        await manager.broadcast_presence(draft_id)


async def _handle(conn: Connection, token_version: int, message: Any) -> None:
    """Process one client message."""
    if not isinstance(message, dict):
        await manager.send(
            conn, {"type": "error", "code": "BAD_MESSAGE", "message": "Send JSON objects."}
        )
        return
    kind = message.get("type")
    if kind == "ping":
        await manager.send(conn, {"type": "pong"})
    elif kind == "focus":
        field = message.get("field")
        conn.editing = field if field in ("title", "body", "details") else None
        await manager.broadcast_presence(conn.draft_id)
    elif kind == "update":
        await _handle_update(conn, token_version, message)
    else:
        await manager.send(
            conn, {"type": "error", "code": "BAD_MESSAGE", "message": f"Unknown type {kind!r}."}
        )


async def _handle_update(conn: Connection, token_version: int, message: dict[str, Any]) -> None:
    client_msg_id = message.get("client_msg_id")
    try:
        change = DraftFieldUpdate.model_validate(message)
    except ValidationError as exc:
        await manager.send(conn, {
            "type": "error", "code": "VALIDATION_ERROR", "client_msg_id": client_msg_id,
            "message": exc.errors()[0]["msg"],
        })  # fmt: skip
        return
    try:
        result = await run_in_threadpool(_apply, conn.user_id, token_version, conn.draft_id, change)
    except draft_service.VersionConflict as exc:
        await manager.send(
            conn, {"type": "conflict", "client_msg_id": client_msg_id, **exc.details}
        )
        return
    except AppError as exc:
        if exc.status_code in (401, 403, 404):
            code = CLOSE_UNAUTHENTICATED if exc.status_code == 401 else CLOSE_FORBIDDEN
            await manager.close(conn, code, "You no longer have access to this draft.")
            await manager.broadcast_presence(conn.draft_id)
            return
        await manager.send(conn, {
            "type": "error", "code": exc.error_code, "message": exc.message,
            "client_msg_id": client_msg_id, "details": exc.details,
        })  # fmt: skip
        return
    except Exception:
        logger.exception("Saving draft %s failed", conn.draft_id)
        await manager.send(conn, {
            "type": "error", "code": "SAVE_FAILED", "client_msg_id": client_msg_id,
            "message": "The change was not saved and the version did not change. Try again.",
        })  # fmt: skip
        return
    payload = result.model_dump(mode="json")
    await manager.send(conn, {"type": "ack", "client_msg_id": client_msg_id, **payload})
    await manager.broadcast(
        conn.draft_id,
        {"type": "updated", **payload, "by": {"id": conn.user_id, "name": conn.user_name}},
        exclude=conn,
    )
