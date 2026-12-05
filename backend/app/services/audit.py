"""Append-only audit trail for moderation and security actions."""

from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog, User


def record(
    db: Session,
    actor: User | None,
    action: str,
    target_type: str,
    target_id: str,
    **details: Any,
) -> AuditLog:
    """Add an audit entry to the current transaction (committed by the caller).

    The entry is written in the same transaction as the action it describes,
    so an action and its audit record are saved together or not at all.
    """
    entry = AuditLog(
        actor_id=actor.id if actor else None,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
    )
    db.add(entry)
    return entry
