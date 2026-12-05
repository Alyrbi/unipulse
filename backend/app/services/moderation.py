"""Moderation workflow: flags, automatic quarantine, decisions and appeals.

State machine of a post::

    published --(3rd distinct open flag)--> quarantined
    quarantined/published --(moderator remove)--> removed
    quarantined/removed --(moderator restore / appeal approved)--> published

Every transition writes an audit entry in the same transaction.
"""

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import policies
from app.config import get_settings
from app.errors import AppError, forbidden
from app.models import (
    Appeal,
    AppealStatus,
    Flag,
    FlagStatus,
    Post,
    PostStatus,
    User,
    utcnow,
)
from app.schemas import AppealCreate, AppealDecision, FlagCreate
from app.services import audit
from app.services.posts import appeal_deadline


def open_flag_count(db: Session, post_id: str) -> int:
    """Number of flags that still count towards quarantine."""
    return db.scalar(
        select(func.count())
        .select_from(Flag)
        .where(Flag.post_id == post_id, Flag.status == FlagStatus.OPEN)
    )


def flag_post(db: Session, reporter: User, post: Post, data: FlagCreate) -> Flag:
    """Record a flag and quarantine the post at the configured threshold."""
    if not policies.can_interact(db, reporter, post):
        raise AppError(404, "NOT_FOUND", "Post not found.")
    if post.author_id == reporter.id:
        raise forbidden("You cannot flag your own post.")
    flag = Flag(post_id=post.id, reporter_id=reporter.id, reason=data.reason, note=data.note)
    db.add(flag)
    try:
        db.flush()  # the UNIQUE(post_id, reporter_id) constraint fires here
    except IntegrityError:
        db.rollback()
        raise AppError(409, "ALREADY_FLAGGED", "You have already flagged this post.") from None
    audit.record(db, reporter, "flag.created", "post", post.id, reason=data.reason.value)
    if open_flag_count(db, post.id) >= get_settings().flag_quarantine_threshold:
        post.status = PostStatus.QUARANTINED
        post.moderated_at = utcnow()
        audit.record(
            db, None, "post.auto_quarantined", "post", post.id,
            threshold=get_settings().flag_quarantine_threshold,
        )  # fmt: skip
    return flag


def _close_open_flags(db: Session, post_id: str, outcome: FlagStatus) -> None:
    db.execute(
        update(Flag)
        .where(Flag.post_id == post_id, Flag.status == FlagStatus.OPEN)
        .values(status=outcome)
    )


def restore_post(db: Session, moderator: User, post: Post, note: str) -> None:
    """Publish the post again and dismiss its open flags."""
    post.status = PostStatus.PUBLISHED
    post.moderated_at = None
    _close_open_flags(db, post.id, FlagStatus.DISMISSED)
    _close_pending_appeals(db, moderator, post, AppealStatus.APPROVED, note)
    audit.record(db, moderator, "post.restored", "post", post.id, note=note)


def remove_post(db: Session, moderator: User, post: Post, note: str) -> None:
    """Hide the post from everyone but its author; upholds open flags."""
    post.status = PostStatus.REMOVED
    post.moderated_at = utcnow()
    _close_open_flags(db, post.id, FlagStatus.UPHELD)
    audit.record(db, moderator, "post.removed", "post", post.id, note=note)


def _close_pending_appeals(
    db: Session, moderator: User, post: Post, status: AppealStatus, note: str
) -> None:
    for appeal in db.scalars(
        select(Appeal).where(Appeal.post_id == post.id, Appeal.status == AppealStatus.PENDING)
    ):
        appeal.status = status
        appeal.decided_by_id = moderator.id
        appeal.decision_note = note
        appeal.decided_at = utcnow()


def submit_appeal(db: Session, author: User, post: Post, data: AppealCreate) -> Appeal:
    """Let an author appeal a quarantine/removal within the appeal window."""
    if post.author_id != author.id:
        raise AppError(404, "NOT_FOUND", "Post not found.")
    deadline = appeal_deadline(post)
    if deadline is None:
        raise AppError(409, "NOT_MODERATED", "Only quarantined or removed posts can be appealed.")
    if utcnow() > deadline:
        raise AppError(409, "APPEAL_WINDOW_CLOSED", "The 7-day appeal window has closed.")
    pending = db.scalar(
        select(Appeal.id).where(Appeal.post_id == post.id, Appeal.status == AppealStatus.PENDING)
    )
    if pending:
        raise AppError(409, "APPEAL_PENDING", "An appeal for this post is already pending.")
    rejected = db.scalar(
        select(Appeal.id).where(
            Appeal.post_id == post.id,
            Appeal.status == AppealStatus.REJECTED,
            Appeal.created_at >= post.moderated_at,
        )
    )
    if rejected:
        raise AppError(409, "APPEAL_ALREADY_DECIDED", "This decision was already appealed.")
    appeal = Appeal(post_id=post.id, author_id=author.id, justification=data.justification)
    db.add(appeal)
    db.flush()
    audit.record(db, author, "appeal.submitted", "appeal", appeal.id, post_id=post.id)
    return appeal


def decide_appeal(db: Session, moderator: User, appeal: Appeal, data: AppealDecision) -> Appeal:
    """Approve (reinstate the post) or reject (the post stays removed)."""
    if appeal.status != AppealStatus.PENDING:
        raise AppError(409, "APPEAL_ALREADY_DECIDED", "This appeal has already been decided.")
    post = appeal.post
    if post.author_id == moderator.id:
        raise forbidden("Moderators cannot decide appeals about their own posts.")
    if data.decision == "approve":
        post.status = PostStatus.PUBLISHED
        post.moderated_at = None
        _close_open_flags(db, post.id, FlagStatus.DISMISSED)
        appeal.status = AppealStatus.APPROVED
    else:
        if post.status == PostStatus.QUARANTINED:
            post.status = PostStatus.REMOVED
        _close_open_flags(db, post.id, FlagStatus.UPHELD)
        appeal.status = AppealStatus.REJECTED
    appeal.decided_by_id = moderator.id
    appeal.decision_note = data.note
    appeal.decided_at = utcnow()
    audit.record(
        db, moderator, f"appeal.{appeal.status.value}", "appeal", appeal.id,
        post_id=post.id, note=data.note,
    )  # fmt: skip
    return appeal


def suspend_user(db: Session, moderator: User, target: User, reason: str) -> None:
    """Suspend an account; its tokens stop working immediately."""
    if target.id == moderator.id:
        raise forbidden("You cannot suspend yourself.")
    target.is_suspended = True
    target.suspension_reason = reason
    target.token_version += 1
    audit.record(db, moderator, "user.suspended", "user", target.id, reason=reason)


def unsuspend_user(db: Session, moderator: User, target: User) -> None:
    """Lift a suspension."""
    target.is_suspended = False
    target.suspension_reason = None
    audit.record(db, moderator, "user.unsuspended", "user", target.id)
