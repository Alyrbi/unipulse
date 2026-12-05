"""Community spaces: create, browse, join/leave and admin membership management."""

from fastapi import APIRouter, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import policies
from app.deps import CurrentUser, DbSession
from app.errors import AppError, error_responses, forbidden, not_found
from app.models import Community, JoinPolicy, MemberRole, Membership, User
from app.schemas import (
    AddMemberRequest,
    CommunityCreate,
    CommunityDetail,
    CommunityOut,
    MemberOut,
    UpdateMemberRequest,
    UserPublic,
)
from app.services import audit

router = APIRouter(prefix="/api/communities", tags=["communities"])


def _member_count(db: Session, community_id: str) -> int:
    return db.scalar(
        select(func.count()).select_from(Membership).where(Membership.community_id == community_id)
    )


def _out(db: Session, user: User, community: Community) -> CommunityOut:
    membership = policies.get_membership(db, user, community.id)
    return CommunityOut(
        id=community.id,
        name=community.name,
        description=community.description,
        type=community.type,
        join_policy=community.join_policy,
        member_count=_member_count(db, community.id),
        my_role=membership.role if membership else None,
        created_at=community.created_at,
    )


def _get(db: Session, community_id: str) -> Community:
    community = db.get(Community, community_id)
    if community is None:
        raise not_found("Community")
    return community


def _require_admin(db: Session, user: User, community: Community) -> None:
    if not policies.is_community_admin(db, user, community.id):
        raise forbidden("Only admins of this community can do this.")


def _admin_count(db: Session, community_id: str) -> int:
    return db.scalar(
        select(func.count())
        .select_from(Membership)
        .where(Membership.community_id == community_id, Membership.role == MemberRole.ADMIN)
    )


@router.get("", response_model=list[CommunityOut], responses=error_responses(401, 403))
def list_communities(
    user: CurrentUser,
    db: DbSession,
    q: str | None = Query(default=None, max_length=100),
    mine: bool = False,
) -> list[CommunityOut]:
    """List or search communities; ``mine=true`` limits to the user's own.

    **Role:** any signed-in user.
    """
    query = select(Community).order_by(Community.name)
    if q:
        query = query.where(Community.name.ilike(f"%{q}%"))
    if mine:
        query = query.join(Membership).where(Membership.user_id == user.id)
    return [_out(db, user, c) for c in db.scalars(query)]


@router.post(
    "",
    response_model=CommunityOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 403, 409, s409="`NAME_TAKEN`."),
)
def create_community(body: CommunityCreate, user: CurrentUser, db: DbSession) -> CommunityOut:
    """Create a community (faculty and moderators); the creator becomes admin.

    **Role:** faculty or moderator.

    Errors: 403 ``FORBIDDEN``, 409 ``NAME_TAKEN``.
    """
    if not policies.can_create_community(user):
        raise forbidden("Only faculty and moderators can create communities.")
    community = Community(
        name=body.name,
        description=body.description,
        type=body.type,
        join_policy=body.join_policy,
        created_by_id=user.id,
    )
    db.add(community)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "NAME_TAKEN", "A community with this name already exists.") from None
    db.add(Membership(user_id=user.id, community_id=community.id, role=MemberRole.ADMIN))
    db.commit()
    return _out(db, user, community)


@router.get(
    "/{community_id}", response_model=CommunityDetail, responses=error_responses(401, 403, 404)
)
def get_community(community_id: str, user: CurrentUser, db: DbSession) -> CommunityDetail:
    """Community details; the member list is shown only to members.

    **Role:** any signed-in user (member list only for members).
    """
    community = _get(db, community_id)
    base = _out(db, user, community)
    members = None
    if base.my_role is not None:
        rows = db.scalars(
            select(Membership)
            .where(Membership.community_id == community.id)
            .order_by(Membership.role, Membership.joined_at)
        )
        members = [
            MemberOut(user=UserPublic.model_validate(m.user), role=m.role, joined_at=m.joined_at)
            for m in rows
        ]
    return CommunityDetail(**base.model_dump(), members=members)


@router.post(
    "/{community_id}/join",
    response_model=CommunityOut,
    responses=error_responses(
        401, 403, 404, 409, s403="`FORBIDDEN`: invite-only community.", s409="`ALREADY_MEMBER`."
    ),
)
def join(community_id: str, user: CurrentUser, db: DbSession) -> CommunityOut:
    """Join an open community. Invite-only communities answer 403.

    **Role:** any signed-in user (open communities only).
    """
    community = _get(db, community_id)
    if policies.is_member(db, user, community.id):
        raise AppError(409, "ALREADY_MEMBER", "You are already a member.")
    if community.join_policy != JoinPolicy.OPEN:
        raise forbidden("This community is invite-only. Ask an admin to add you.")
    db.add(Membership(user_id=user.id, community_id=community.id))
    db.commit()
    return _out(db, user, community)


@router.post(
    "/{community_id}/leave",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 403, 404, 409, s409="`NOT_MEMBER` or `LAST_ADMIN`."),
)
def leave(community_id: str, user: CurrentUser, db: DbSession) -> None:
    """Leave a community. The last admin must hand over first (409).

    **Role:** member of the community.
    """
    community = _get(db, community_id)
    membership = policies.get_membership(db, user, community.id)
    if membership is None:
        raise AppError(409, "NOT_MEMBER", "You are not a member.")
    if membership.role == MemberRole.ADMIN and _admin_count(db, community.id) == 1:
        raise AppError(409, "LAST_ADMIN", "Make someone else an admin before leaving.")
    db.delete(membership)
    db.commit()


@router.post(
    "/{community_id}/members",
    response_model=MemberOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 403, 404, 409, s409="`ALREADY_MEMBER`."),
)
def add_member(
    community_id: str, body: AddMemberRequest, user: CurrentUser, db: DbSession
) -> MemberOut:
    """Admin adds a user by email (the way into invite-only communities).

    **Role:** admin of the community.
    """
    community = _get(db, community_id)
    _require_admin(db, user, community)
    target = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if target is None:
        raise not_found("User")
    if policies.is_member(db, target, community.id):
        raise AppError(409, "ALREADY_MEMBER", "That user is already a member.")
    membership = Membership(user_id=target.id, community_id=community.id)
    db.add(membership)
    db.commit()
    return MemberOut(
        user=UserPublic.model_validate(target), role=membership.role, joined_at=membership.joined_at
    )


@router.patch(
    "/{community_id}/members/{user_id}",
    response_model=MemberOut,
    responses=error_responses(401, 403, 404, 409, s409="`LAST_ADMIN`."),
)
def update_member(
    community_id: str, user_id: str, body: UpdateMemberRequest, user: CurrentUser, db: DbSession
) -> MemberOut:
    """Admin promotes a member to admin or demotes an admin to member.

    **Role:** admin of the community.
    """
    community = _get(db, community_id)
    _require_admin(db, user, community)
    target = db.get(User, user_id)
    membership = policies.get_membership(db, target, community.id) if target else None
    if membership is None:
        raise not_found("Member")
    if (
        membership.role == MemberRole.ADMIN
        and body.role == MemberRole.MEMBER
        and _admin_count(db, community.id) == 1
    ):
        raise AppError(409, "LAST_ADMIN", "A community needs at least one admin.")
    membership.role = body.role
    audit.record(
        db, user, "community.member_role_changed", "community", community.id,
        user_id=user_id, role=body.role.value,
    )  # fmt: skip
    db.commit()
    return MemberOut(
        user=UserPublic.model_validate(target), role=membership.role, joined_at=membership.joined_at
    )


@router.delete(
    "/{community_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 403, 404, 409, s409="`LAST_ADMIN`."),
)
def remove_member(community_id: str, user_id: str, user: CurrentUser, db: DbSession) -> None:
    """Admin removes a member; they lose access to community-only posts at once.

    **Role:** admin of the community.
    """
    community = _get(db, community_id)
    _require_admin(db, user, community)
    target = db.get(User, user_id)
    membership = policies.get_membership(db, target, community.id) if target else None
    if membership is None:
        raise not_found("Member")
    if membership.role == MemberRole.ADMIN and _admin_count(db, community.id) == 1:
        raise AppError(409, "LAST_ADMIN", "A community needs at least one admin.")
    db.delete(membership)
    audit.record(db, user, "community.member_removed", "community", community.id, user_id=user_id)
    db.commit()
