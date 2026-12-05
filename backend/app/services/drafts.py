"""Collaborative drafts: versioned field updates, co-editors and publishing.

Concurrency rule (A1 ADR-02, revised): each field group (``title``, ``body``,
``details``) has its own version number. An update names the version it was
based on; the database row is changed with a compare-and-swap::

    UPDATE drafts SET title=?, title_version=title_version+1
    WHERE id=? AND status='open' AND title_version=?

If another editor got there first, no row matches and the caller receives a
``VERSION_CONFLICT`` carrying the current value, so nothing is silently lost.
Both the WebSocket channel and the REST fallback use this module.
"""

from typing import Any

from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import policies
from app.errors import AppError, forbidden, not_found
from app.models import Community, Draft, DraftCoeditor, DraftStatus, User, utcnow
from app.schemas import (
    BODY_HTML_MAX,
    BODY_TEXT_MAX,
    TITLE_MAX,
    DraftDetails,
    DraftFieldUpdate,
    DraftFieldUpdated,
    DraftOut,
    DraftVersions,
    PostCreate,
    UserPublic,
)
from app.services import audit
from app.services.posts import create_post
from app.services.rich_text import html_to_text, sanitize_html


class VersionConflict(AppError):
    """Raised when an update was based on an outdated field version."""

    def __init__(self, field: str, current_version: int, current_value: Any) -> None:
        super().__init__(
            409,
            "VERSION_CONFLICT",
            f"Someone else changed the {field} first. Review their version and re-apply.",
            {
                "field": field,
                "current_version": current_version,
                "current_value": current_value,
            },
        )


def get_accessible_draft(db: Session, user: User, draft_id: str) -> Draft:
    """Load a draft the user may open, or 404 (hidden drafts look missing)."""
    draft = db.get(Draft, draft_id)
    if draft is None or not policies.can_access_draft(db, user, draft):
        raise not_found("Draft")
    return draft


def details_of(draft: Draft) -> DraftDetails:
    """The draft's details group as a validated model."""
    return DraftDetails.model_validate(draft.details or {})


def field_value(draft: Draft, field: str) -> Any:
    """Current JSON value of a field group."""
    if field == "title":
        return draft.title
    if field == "body":
        return draft.body_html
    return details_of(draft).model_dump(mode="json")


def field_version(draft: Draft, field: str) -> int:
    """Current version number of a field group."""
    return getattr(draft, f"{field}_version")


def serialize_draft(db: Session, viewer: User, draft: Draft) -> DraftOut:
    """Build the full draft view for an author or co-editor."""
    coeditors = db.scalars(select(DraftCoeditor).where(DraftCoeditor.draft_id == draft.id)).all()
    return DraftOut(
        id=draft.id,
        author=UserPublic.model_validate(draft.author),
        status=draft.status,
        title=draft.title,
        body_html=draft.body_html,
        details=details_of(draft),
        versions=DraftVersions(
            title=draft.title_version, body=draft.body_version, details=draft.details_version
        ),
        coeditors=[UserPublic.model_validate(c.user) for c in coeditors],
        published_post_id=draft.published_post_id,
        updated_at=draft.updated_at,
        can_manage=policies.can_manage_draft(viewer, draft),
    )


def _validated_values(db: Session, field: str, value: Any) -> dict[str, Any]:
    """Turn a client value into the column values to store, or raise 422."""

    def invalid(message: str) -> AppError:
        return AppError(
            422, "VALIDATION_ERROR", message, {"fields": [{"field": field, "message": message}]}
        )

    if field == "title":
        if not isinstance(value, str) or len(value.strip()) > TITLE_MAX:
            raise invalid(f"The title must be text of at most {TITLE_MAX} characters.")
        return {"title": value.strip()}
    if field == "body":
        if not isinstance(value, str) or len(value) > BODY_HTML_MAX:
            raise invalid("The body must be HTML text.")
        safe = sanitize_html(value)
        text = html_to_text(safe)
        if len(text) > BODY_TEXT_MAX:
            raise invalid(f"The body must be at most {BODY_TEXT_MAX} characters of text.")
        return {"body_html": safe, "body_text": text}
    try:
        details = DraftDetails.model_validate(value)
    except ValidationError as exc:
        raise invalid(exc.errors()[0]["msg"]) from None
    if details.community_id is not None and db.get(Community, details.community_id) is None:
        raise invalid("That community does not exist.")
    return {"details": details.model_dump(mode="json")}


def apply_update(
    db: Session, user: User, draft_id: str, change: DraftFieldUpdate
) -> DraftFieldUpdated:
    """Apply one versioned change for ``user``; commit and return the new state.

    Raises 404 if the user may not access the draft, 409 ``DRAFT_CLOSED``
    after publishing, 409 ``VERSION_CONFLICT`` on a stale base version, and
    422 for invalid values.
    """
    draft = get_accessible_draft(db, user, draft_id)
    values = _validated_values(db, change.field, change.value)
    version_col = getattr(Draft, f"{change.field}_version")
    result = db.execute(
        update(Draft)
        .where(
            Draft.id == draft_id,
            Draft.status == DraftStatus.OPEN,
            version_col == change.base_version,
        )
        .values(**values, **{version_col.key: version_col + 1}, updated_at=utcnow())
        .execution_options(synchronize_session=False)
    )
    db.commit()
    db.refresh(draft)
    if result.rowcount != 1:
        if draft.status != DraftStatus.OPEN:
            raise AppError(409, "DRAFT_CLOSED", "This draft has already been published.")
        raise VersionConflict(
            change.field, field_version(draft, change.field), field_value(draft, change.field)
        )
    return DraftFieldUpdated(
        field=change.field,
        version=field_version(draft, change.field),
        value=field_value(draft, change.field),
    )


def add_coeditor(db: Session, author: User, draft: Draft, invitee: User) -> None:
    """Invite a co-editor (author only)."""
    if not policies.can_manage_draft(author, draft):
        raise forbidden("Only the draft's author can invite co-editors.")
    if invitee.id == draft.author_id:
        raise AppError(409, "ALREADY_EDITOR", "The author is already an editor.")
    if policies.is_coeditor(db, invitee, draft):
        raise AppError(409, "ALREADY_EDITOR", "That user is already a co-editor.")
    db.add(DraftCoeditor(draft_id=draft.id, user_id=invitee.id))


def remove_coeditor(db: Session, author: User, draft: Draft, user_id: str) -> None:
    """Remove a co-editor (author only). The caller disconnects their socket."""
    if not policies.can_manage_draft(author, draft):
        raise forbidden("Only the draft's author can remove co-editors.")
    link = db.scalar(
        select(DraftCoeditor).where(
            DraftCoeditor.draft_id == draft.id, DraftCoeditor.user_id == user_id
        )
    )
    if link is None:
        raise not_found("Co-editor")
    db.delete(link)
    audit.record(db, author, "draft.coeditor_removed", "draft", draft.id, user_id=user_id)


def publish_draft(db: Session, author: User, draft: Draft) -> str:
    """Turn the draft into a post using the normal post rules; return its id."""
    if not policies.can_manage_draft(author, draft):
        raise forbidden("Only the draft's author can publish it.")
    if draft.status != DraftStatus.OPEN:
        raise AppError(409, "DRAFT_CLOSED", "This draft has already been published.")
    details = details_of(draft)
    try:
        payload = PostCreate(
            title=draft.title,
            body_html=draft.body_html or "<p></p>",
            **details.model_dump(),
        )
    except ValidationError as exc:
        fields = [
            {"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()
        ]
        raise AppError(
            422, "VALIDATION_ERROR", "The draft is not ready to publish.", {"fields": fields}
        ) from None
    post = create_post(db, author, payload)
    db.flush()
    draft.status = DraftStatus.PUBLISHED
    draft.published_post_id = post.id
    draft.updated_at = utcnow()
    return post.id
