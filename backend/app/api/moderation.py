"""Moderator tools: triage queue, decisions, appeals, suspensions, audit log.

Every endpoint here requires the moderator role (403 otherwise).
"""

from fastapi import APIRouter, Query
from sqlalchemy import exists, or_, select

from app.deps import DbSession, Moderator
from app.errors import error_responses, not_found
from app.models import (
    Appeal,
    AppealStatus,
    AuditLog,
    Flag,
    FlagStatus,
    Post,
    PostStatus,
    User,
)
from app.realtime.manager import manager
from app.schemas import (
    AppealDecision,
    AppealOut,
    AppealQueueItem,
    AuditOut,
    FlagOut,
    ModerationNote,
    PostOut,
    QueueItem,
    SuspendRequest,
    UserMe,
    UserPublic,
)
from app.services import moderation as moderation_service
from app.services.posts import serialize_post

router = APIRouter(prefix="/api/moderation", tags=["moderation"])


def _get_post(db, post_id: str) -> Post:
    post = db.get(Post, post_id)
    if post is None:
        raise not_found("Post")
    return post


@router.get("/queue", response_model=list[QueueItem], responses=error_responses(401, 403))
def queue(moderator: Moderator, db: DbSession) -> list[QueueItem]:
    """Posts that are quarantined or carry open flags, most-flagged first.

    **Role:** moderator.
    """
    has_open_flag = exists().where(Flag.post_id == Post.id, Flag.status == FlagStatus.OPEN)
    posts = db.scalars(
        select(Post).where(or_(Post.status == PostStatus.QUARANTINED, has_open_flag))
    ).all()
    items = []
    for post in posts:
        flags = db.scalars(
            select(Flag).where(Flag.post_id == post.id).order_by(Flag.created_at.desc())
        ).all()
        items.append(
            QueueItem(
                post=serialize_post(db, moderator, post),
                open_flag_count=sum(f.status == FlagStatus.OPEN for f in flags),
                flags=[
                    FlagOut(
                        id=f.id,
                        reason=f.reason,
                        note=f.note,
                        status=f.status,
                        reporter=UserPublic.model_validate(f.reporter),
                        created_at=f.created_at,
                    )  # fmt: skip
                    for f in flags
                ],
            )
        )
    items.sort(key=lambda i: (i.post.status != PostStatus.QUARANTINED, -i.open_flag_count))
    return items


@router.post(
    "/posts/{post_id}/restore", response_model=PostOut, responses=error_responses(401, 403, 404)
)
def restore(post_id: str, body: ModerationNote, moderator: Moderator, db: DbSession) -> PostOut:
    """Reinstate a post and dismiss its open flags.

    **Role:** moderator.
    """
    post = _get_post(db, post_id)
    moderation_service.restore_post(db, moderator, post, body.note)
    db.commit()
    return serialize_post(db, moderator, post)


@router.post(
    "/posts/{post_id}/remove", response_model=PostOut, responses=error_responses(401, 403, 404)
)
def remove(post_id: str, body: ModerationNote, moderator: Moderator, db: DbSession) -> PostOut:
    """Remove a post from every feed (the author may appeal within 7 days).

    **Role:** moderator.
    """
    post = _get_post(db, post_id)
    moderation_service.remove_post(db, moderator, post, body.note)
    db.commit()
    return serialize_post(db, moderator, post)


@router.get("/appeals", response_model=list[AppealQueueItem], responses=error_responses(401, 403))
def appeals(
    moderator: Moderator, db: DbSession, status: AppealStatus = AppealStatus.PENDING
) -> list[AppealQueueItem]:
    """Appeals in a given state (default: pending), oldest first.

    **Role:** moderator.
    """
    rows = db.scalars(
        select(Appeal).where(Appeal.status == status).order_by(Appeal.created_at)
    ).all()
    return [
        AppealQueueItem(
            **AppealOut.model_validate(a).model_dump(), post=serialize_post(db, moderator, a.post)
        )
        for a in rows
    ]


@router.post(
    "/appeals/{appeal_id}/decision",
    response_model=AppealOut,
    responses=error_responses(401, 403, 404, 409, s409="`APPEAL_ALREADY_DECIDED`."),
)
def decide(appeal_id: str, body: AppealDecision, moderator: Moderator, db: DbSession) -> AppealOut:
    """Approve (reinstate) or reject an appeal. Errors: 403 own post, 409 decided.

    **Role:** moderator (not for appeals about their own posts).
    """
    appeal = db.get(Appeal, appeal_id)
    if appeal is None:
        raise not_found("Appeal")
    moderation_service.decide_appeal(db, moderator, appeal, body)
    db.commit()
    return AppealOut.model_validate(appeal)


@router.post(
    "/users/{user_id}/suspend", response_model=UserMe, responses=error_responses(401, 403, 404)
)
def suspend(user_id: str, body: SuspendRequest, moderator: Moderator, db: DbSession) -> UserMe:
    """Suspend an account: its tokens stop working and live sockets close.

    **Role:** moderator.
    """
    target = db.get(User, user_id)
    if target is None:
        raise not_found("User")
    moderation_service.suspend_user(db, moderator, target, body.reason)
    db.commit()
    manager.kick_user(target.id, "Your account has been suspended.")
    return UserMe.model_validate(target)


@router.post(
    "/users/{user_id}/unsuspend", response_model=UserMe, responses=error_responses(401, 403, 404)
)
def unsuspend(user_id: str, moderator: Moderator, db: DbSession) -> UserMe:
    """Lift a suspension.

    **Role:** moderator.
    """
    target = db.get(User, user_id)
    if target is None:
        raise not_found("User")
    moderation_service.unsuspend_user(db, moderator, target)
    db.commit()
    return UserMe.model_validate(target)


@router.get("/users", response_model=list[UserMe], responses=error_responses(401, 403))
def users(moderator: Moderator, db: DbSession, suspended_only: bool = False) -> list[UserMe]:
    """All users (for the suspend/unsuspend screen).

    **Role:** moderator.
    """
    query = select(User).order_by(User.name)
    if suspended_only:
        query = query.where(User.is_suspended.is_(True))
    return [UserMe.model_validate(u) for u in db.scalars(query)]


@router.get("/audit-log", response_model=list[AuditOut], responses=error_responses(401, 403))
def audit_log(
    moderator: Moderator, db: DbSession, limit: int = Query(default=100, ge=1, le=500)
) -> list[AuditOut]:
    """Most recent audit entries (append-only; kept for 365 days per NFR-AUDIT-01).

    **Role:** moderator.
    """
    rows = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit))
    return [
        AuditOut(
            id=r.id,
            created_at=r.created_at,
            actor=UserPublic.model_validate(r.actor) if r.actor else None,
            action=r.action,
            target_type=r.target_type,
            target_id=r.target_id,
            details=r.details or {},
        )  # fmt: skip
        for r in rows
    ]
