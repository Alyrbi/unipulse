"""Post business rules: body validation, creation, editing and serialisation."""

from collections.abc import Sequence
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import policies
from app.config import get_settings
from app.errors import AppError, not_found
from app.models import (
    Appeal,
    AppealStatus,
    Comment,
    CommentStatus,
    Community,
    Post,
    PostRevision,
    PostStatus,
    Role,
    Rsvp,
    RsvpStatus,
    User,
    utcnow,
)
from app.schemas import (
    BODY_TEXT_MAX,
    BODY_TEXT_MIN,
    AppealOut,
    CommunityRef,
    PostCreate,
    PostOut,
    PostUpdate,
    RsvpCounts,
    UserPublic,
)
from app.services.rich_text import html_to_text, sanitize_html


def clean_body(body_html: str) -> tuple[str, str]:
    """Sanitise a rich-text body and enforce the 5–5,000 character text rule."""
    safe = sanitize_html(body_html)
    text = html_to_text(safe)
    if not BODY_TEXT_MIN <= len(text) <= BODY_TEXT_MAX:
        raise AppError(
            422,
            "VALIDATION_ERROR",
            f"The body must contain {BODY_TEXT_MIN}–{BODY_TEXT_MAX} characters of text.",
            {"fields": [{"field": "body_html", "message": f"{len(text)} characters"}]},
        )
    return safe, text


def get_visible_post(db: Session, user: User | None, post_id: str) -> Post:
    """Load a post the user may see, or raise 404 (also for hidden posts)."""
    post = db.get(Post, post_id)
    if post is None or not policies.can_view_post(db, user, post):
        raise not_found("Post")
    return post


def load_community(db: Session, community_id: str | None) -> Community | None:
    """Load a community by id (``None`` passes through) or raise 404."""
    if community_id is None:
        return None
    community = db.get(Community, community_id)
    if community is None:
        raise not_found("Community")
    return community


def _apply_event_fields(post: Post) -> None:
    if not post.is_event:
        post.event_date = post.event_time = post.event_venue = None


def create_post(db: Session, author: User, data: PostCreate) -> Post:
    """Validate audience rules and store a new published post."""
    community = load_community(db, data.community_id)
    policies.check_can_publish(db, author, data.audience, community)
    body_html, body_text = clean_body(data.body_html)
    post = Post(
        author_id=author.id,
        community_id=community.id if community else None,
        title=data.title,
        body_html=body_html,
        body_text=body_text,
        audience=data.audience,
        tags=data.tags,
        is_event=data.is_event,
        event_date=data.event_date,
        event_time=data.event_time,
        event_venue=data.event_venue,
        summary=data.summary or None,
        summary_source=(data.summary_source or "author") if data.summary else None,
    )
    _apply_event_fields(post)
    db.add(post)
    return post


def update_post(db: Session, editor: User, post: Post, data: PostUpdate) -> Post:
    """Apply an author's edit, keeping the previous version as a revision."""
    changes = data.model_dump(exclude_unset=True)
    if "audience" in changes:
        policies.check_can_publish(db, editor, data.audience, post.community)
    if "title" in changes or "body_html" in changes:
        db.add(
            PostRevision(
                post_id=post.id,
                title=post.title,
                body_html=post.body_html,
                edited_by_id=editor.id,
            )
        )
    if data.body_html is not None:
        post.body_html, post.body_text = clean_body(data.body_html)
    # Required columns ignore an explicit null; event columns may be cleared.
    for field in ("title", "audience", "tags", "is_event"):
        if changes.get(field) is not None:
            setattr(post, field, changes[field])
    for field in ("event_date", "event_time", "event_venue"):
        if field in changes:
            setattr(post, field, changes[field])
    if "summary" in changes:
        post.summary = data.summary or None
        post.summary_source = (data.summary_source or "author") if data.summary else None
    _apply_event_fields(post)
    post.updated_at = utcnow()
    return post


def appeal_deadline(post: Post):
    """End of the appeal window for a moderated post, else ``None``."""
    if post.status == PostStatus.PUBLISHED or post.moderated_at is None:
        return None
    return post.moderated_at + timedelta(days=get_settings().appeal_window_days)


def can_appeal(post: Post, latest: Appeal | None) -> bool:
    """Whether the author may appeal now (mirrors moderation.submit_appeal)."""
    deadline = appeal_deadline(post)
    if deadline is None or utcnow() > deadline:
        return False
    if latest is None:
        return True
    if latest.status == AppealStatus.PENDING:
        return False
    # A decided appeal blocks a new one only if it was about this moderation.
    return latest.created_at < post.moderated_at


def serialize_posts(db: Session, viewer: User | None, posts: Sequence[Post]) -> list[PostOut]:
    """Build ``PostOut`` objects, batching the count queries for a page."""
    ids = [p.id for p in posts]
    if not ids:
        return []
    comment_counts = dict(
        db.execute(
            select(Comment.post_id, func.count())
            .where(Comment.post_id.in_(ids), Comment.status == CommentStatus.VISIBLE)
            .group_by(Comment.post_id)
        ).all()
    )
    rsvp_counts: dict[str, RsvpCounts] = {pid: RsvpCounts() for pid in ids}
    for post_id, status, count in db.execute(
        select(Rsvp.post_id, Rsvp.status, func.count())
        .where(Rsvp.post_id.in_(ids))
        .group_by(Rsvp.post_id, Rsvp.status)
    ).all():
        setattr(rsvp_counts[post_id], RsvpStatus(status).value, count)
    my_rsvps: dict[str, RsvpStatus] = {}
    if viewer is not None:
        my_rsvps = dict(
            db.execute(
                select(Rsvp.post_id, Rsvp.status).where(
                    Rsvp.post_id.in_(ids), Rsvp.user_id == viewer.id
                )
            ).all()
        )

    result = []
    for post in posts:
        is_author = viewer is not None and post.author_id == viewer.id
        is_moderator = viewer is not None and viewer.role == Role.MODERATOR
        out = PostOut(
            id=post.id,
            title=post.title,
            body_html=post.body_html,
            audience=post.audience,
            status=post.status,
            community=CommunityRef.model_validate(post.community) if post.community else None,
            author=UserPublic.model_validate(post.author),
            tags=post.tags or [],
            is_event=post.is_event,
            event_date=post.event_date,
            event_time=post.event_time,
            event_venue=post.event_venue,
            summary=post.summary,
            summary_source=post.summary_source,
            created_at=post.created_at,
            updated_at=post.updated_at,
            edited=bool(post.revisions),
            comment_count=comment_counts.get(post.id, 0),
            rsvp_counts=rsvp_counts[post.id],
            my_rsvp=my_rsvps.get(post.id),
            can_edit=viewer is not None and policies.can_edit_post(viewer, post),
            can_delete=viewer is not None and policies.can_delete_post(viewer, post),
        )
        if is_author or is_moderator:
            latest = db.scalar(
                select(Appeal).where(Appeal.post_id == post.id).order_by(Appeal.created_at.desc())
            )
            out.appeal = AppealOut.model_validate(latest) if latest else None
            out.appeal_deadline = appeal_deadline(post)
            out.can_appeal = is_author and can_appeal(post, latest)
        result.append(out)
    return result


def serialize_post(db: Session, viewer: User | None, post: Post) -> PostOut:
    """Build one ``PostOut``."""
    return serialize_posts(db, viewer, [post])[0]
