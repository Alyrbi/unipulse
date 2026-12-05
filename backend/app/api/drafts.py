"""Shared drafts: create, list, co-editors, REST edit fallback and publishing.

Live editing happens over ``/ws/drafts/{id}`` (app/realtime/drafts_ws.py).
``PATCH /api/drafts/{id}`` applies the same versioned update over HTTP - the
manual-save fallback from A1 risk R-01 - and its result is pushed to anyone
connected to the draft's channel.
"""

from fastapi import APIRouter, status
from sqlalchemy import func, or_, select

from app.deps import CurrentUser, DbSession
from app.errors import error_responses, forbidden, not_found
from app.models import Draft, DraftCoeditor, User
from app.realtime.manager import manager
from app.schemas import (
    CoeditorAdd,
    DraftCreate,
    DraftFieldUpdate,
    DraftFieldUpdated,
    DraftOut,
    DraftSummary,
    PublishResult,
    UserPublic,
)
from app.services import drafts as draft_service

router = APIRouter(prefix="/api/drafts", tags=["drafts"])


@router.get("", response_model=list[DraftSummary], responses=error_responses(401, 403))
def list_drafts(user: CurrentUser, db: DbSession) -> list[DraftSummary]:
    """Drafts the user wrote or was invited to, most recently changed first.

    **Role:** any signed-in user.
    """
    coediting = select(DraftCoeditor.draft_id).where(DraftCoeditor.user_id == user.id)
    rows = db.scalars(
        select(Draft)
        .where(or_(Draft.author_id == user.id, Draft.id.in_(coediting)))
        .order_by(Draft.updated_at.desc())
    )
    return [
        DraftSummary(
            id=d.id,
            title=d.title,
            status=d.status,
            author=UserPublic.model_validate(d.author),
            updated_at=d.updated_at,
            is_author=d.author_id == user.id,
        )  # fmt: skip
        for d in rows
    ]


@router.post(
    "",
    response_model=DraftOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 403),
)
def create_draft(body: DraftCreate, user: CurrentUser, db: DbSession) -> DraftOut:
    """Start a new draft owned by the signed-in user.

    **Role:** any signed-in user.
    """
    draft = Draft(author_id=user.id, title=body.title, details=body.details.model_dump(mode="json"))
    db.add(draft)
    db.commit()
    return draft_service.serialize_draft(db, user, draft)


@router.get("/{draft_id}", response_model=DraftOut, responses=error_responses(401, 403, 404))
def get_draft(draft_id: str, user: CurrentUser, db: DbSession) -> DraftOut:
    """A draft (author and co-editors only; others get 404).

    **Role:** author or co-editor of the draft.
    """
    draft = draft_service.get_accessible_draft(db, user, draft_id)
    return draft_service.serialize_draft(db, user, draft)


@router.patch(
    "/{draft_id}",
    response_model=DraftFieldUpdated,
    responses=error_responses(
        401,
        403,
        404,
        409,
        s409=(
            "`VERSION_CONFLICT` (details: `field`, `current_version`, `current_value`) "
            "or `DRAFT_CLOSED`."
        ),
    ),
)
def update_draft(
    draft_id: str, body: DraftFieldUpdate, user: CurrentUser, db: DbSession
) -> DraftFieldUpdated:
    """Versioned update of one field group (REST twin of the WebSocket ``update``).

    **Role:** author or co-editor of the draft.

    Errors: 404, 409 ``VERSION_CONFLICT`` (details carry the current value and
    version), 409 ``DRAFT_CLOSED``, 422.
    """
    result = draft_service.apply_update(db, user, draft_id, body)
    manager.notify(
        draft_id,
        {
            "type": "updated",
            **result.model_dump(mode="json"),
            "by": {"id": user.id, "name": user.name},
        },
    )
    return result


@router.delete(
    "/{draft_id}", status_code=status.HTTP_204_NO_CONTENT, responses=error_responses(401, 403, 404)
)
def delete_draft(draft_id: str, user: CurrentUser, db: DbSession) -> None:
    """Delete a draft (author only); connected editors are disconnected.

    **Role:** author of the draft.
    """
    draft = draft_service.get_accessible_draft(db, user, draft_id)
    if draft.author_id != user.id:
        raise forbidden("Only the author can delete this draft.")
    db.delete(draft)
    db.commit()
    manager.close_room(draft_id, {"type": "deleted", "message": "The author deleted this draft."})


@router.post(
    "/{draft_id}/coeditors",
    response_model=DraftOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(
        401,
        403,
        404,
        409,
        s404="`NOT_FOUND`: no such draft for you, or no active user with that email.",
        s409="`ALREADY_EDITOR`.",
    ),
)
def add_coeditor(draft_id: str, body: CoeditorAdd, user: CurrentUser, db: DbSession) -> DraftOut:
    """Invite a co-editor by email (author only).

    **Role:** author of the draft.
    """
    draft = draft_service.get_accessible_draft(db, user, draft_id)
    invitee = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if invitee is None or invitee.is_suspended:
        raise not_found("User")
    draft_service.add_coeditor(db, user, draft, invitee)
    db.commit()
    out = draft_service.serialize_draft(db, user, draft)
    manager.notify(
        draft_id, {"type": "coeditors", "coeditors": [c.model_dump() for c in out.coeditors]}
    )
    return out


@router.delete(
    "/{draft_id}/coeditors/{user_id}",
    response_model=DraftOut,
    responses=error_responses(401, 403, 404),
)
def remove_coeditor(draft_id: str, user_id: str, user: CurrentUser, db: DbSession) -> DraftOut:
    """Remove a co-editor (author only). Their live connection closes at once.

    **Role:** author of the draft.
    """
    draft = draft_service.get_accessible_draft(db, user, draft_id)
    draft_service.remove_coeditor(db, user, draft, user_id)
    db.commit()
    manager.kick_user(user_id, "The author removed you from this draft.", draft_id=draft_id)
    out = draft_service.serialize_draft(db, user, draft)
    manager.notify(
        draft_id, {"type": "coeditors", "coeditors": [c.model_dump() for c in out.coeditors]}
    )
    return out


@router.post(
    "/{draft_id}/publish",
    response_model=PublishResult,
    responses=error_responses(401, 403, 404, 409, s409="`DRAFT_CLOSED`."),
)
def publish(draft_id: str, user: CurrentUser, db: DbSession) -> PublishResult:
    """Publish the draft as a post (author only), applying the normal post rules.

    **Role:** author of the draft.
    """
    draft = draft_service.get_accessible_draft(db, user, draft_id)
    post_id = draft_service.publish_draft(db, user, draft)
    db.commit()
    manager.close_room(
        draft_id,
        {"type": "published", "post_id": post_id, "message": "The draft was published."},
    )
    return PublishResult(post_id=post_id)
