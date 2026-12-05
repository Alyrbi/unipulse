"""Audience and role rules: the single place that decides who may do what.

REST routers, the WebSocket channel and the AI feature all call these
functions, so the three paths cannot drift apart. ``docs/access-rules.md``
describes the same rules in prose.

Visibility of a *published* post:

=============  ==========================================
audience       visible to
=============  ==========================================
public         everyone, including anonymous visitors
campus         any signed-in user
community      members of the post's community
faculty_only   users with the faculty role
=============  ==========================================

Authors always see their own posts. Quarantined and removed posts are
visible only to their author and to moderators. Moderators can also open any
post that is under moderation (open flags), because they cannot judge
content they cannot read; outside moderation they follow the normal rules.
"""

from sqlalchemy import ColumnElement, and_, false, or_, select, true
from sqlalchemy.orm import Session

from app.errors import AppError, forbidden
from app.models import (
    Audience,
    Comment,
    Community,
    Draft,
    DraftCoeditor,
    Flag,
    FlagStatus,
    MemberRole,
    Membership,
    Post,
    PostStatus,
    Role,
    User,
)

# --- communities ---------------------------------------------------------


def get_membership(db: Session, user: User | None, community_id: str) -> Membership | None:
    """The user's membership row in a community, if any."""
    if user is None:
        return None
    return db.scalar(
        select(Membership).where(
            Membership.user_id == user.id, Membership.community_id == community_id
        )
    )


def is_member(db: Session, user: User | None, community_id: str | None) -> bool:
    """True if the user belongs to the community (any community role)."""
    return community_id is not None and get_membership(db, user, community_id) is not None


def is_community_admin(db: Session, user: User | None, community_id: str | None) -> bool:
    """True if the user is an admin (club executive) of the community."""
    if community_id is None:
        return False
    membership = get_membership(db, user, community_id)
    return membership is not None and membership.role == MemberRole.ADMIN


def can_create_community(user: User) -> bool:
    """Faculty and moderators may create communities."""
    return user.role in (Role.FACULTY, Role.MODERATOR)


# --- post visibility ----------------------------------------------------


def _audience_allows(db: Session, user: User | None, post: Post) -> bool:
    if post.audience == Audience.PUBLIC:
        return True
    if user is None:
        return False
    if post.audience == Audience.CAMPUS:
        return True
    if post.audience == Audience.COMMUNITY:
        return is_member(db, user, post.community_id)
    if post.audience == Audience.FACULTY_ONLY:
        return user.role == Role.FACULTY
    return False


def is_under_moderation(db: Session, post: Post) -> bool:
    """True if the post is quarantined/removed or has open flags."""
    if post.status != PostStatus.PUBLISHED:
        return True
    open_flag = db.scalar(
        select(Flag.id).where(Flag.post_id == post.id, Flag.status == FlagStatus.OPEN)
    )
    return open_flag is not None


def can_view_post(db: Session, user: User | None, post: Post) -> bool:
    """Whether ``user`` (``None`` = anonymous) may read ``post``."""
    if user is not None and post.author_id == user.id:
        return True
    if user is not None and user.role == Role.MODERATOR and is_under_moderation(db, post):
        return True
    if post.status != PostStatus.PUBLISHED:
        return False
    return _audience_allows(db, user, post)


def visible_posts_clause(db: Session, user: User | None) -> ColumnElement[bool]:
    """SQL condition matching exactly the published posts ``user`` may see.

    Used by feed queries so that hidden posts are never loaded at all,
    mirroring ``can_view_post`` for published posts.
    """
    published = Post.status == PostStatus.PUBLISHED
    if user is None:
        return and_(published, Post.audience == Audience.PUBLIC)
    member_of = select(Membership.community_id).where(Membership.user_id == user.id)
    return and_(
        published,
        or_(
            Post.audience.in_([Audience.PUBLIC, Audience.CAMPUS]),
            and_(Post.audience == Audience.COMMUNITY, Post.community_id.in_(member_of)),
            and_(
                Post.audience == Audience.FACULTY_ONLY,
                true() if user.role == Role.FACULTY else false(),
            ),
            Post.author_id == user.id,
        ),
    )


# --- post authoring ----------------------------------------------------


def check_can_publish(
    db: Session, user: User, audience: Audience, community: Community | None
) -> None:
    """Raise 403 unless ``user`` may publish to ``audience`` in ``community``.

    * attaching a post to a community requires membership of it;
    * ``community`` audience requires a community;
    * ``faculty_only`` requires the faculty role;
    * ``public`` (visible off campus) requires faculty or community admin.
    """
    if community is not None and not is_member(db, user, community.id):
        raise forbidden("You can only post in communities you belong to.")
    if audience == Audience.COMMUNITY and community is None:
        raise AppError(422, "VALIDATION_ERROR", "A community audience needs a community.")
    if audience == Audience.FACULTY_ONLY and user.role != Role.FACULTY:
        raise forbidden("Only faculty can publish faculty-only posts.")
    if audience == Audience.PUBLIC and not (
        user.role == Role.FACULTY
        or (community is not None and is_community_admin(db, user, community.id))
    ):
        raise forbidden("Public posts can be published by faculty or by community admins.")


def can_edit_post(user: User, post: Post) -> bool:
    """Only the author edits, and not after a moderator removed the post."""
    return post.author_id == user.id and post.status != PostStatus.REMOVED


def can_delete_post(user: User, post: Post) -> bool:
    """The author or a moderator may delete a post."""
    return post.author_id == user.id or user.role == Role.MODERATOR


def can_interact(db: Session, user: User, post: Post) -> bool:
    """Comment/RSVP/flag: the user must see the post and it must be published."""
    return post.status == PostStatus.PUBLISHED and can_view_post(db, user, post)


def can_remove_comment(db: Session, user: User, comment: Comment, post: Post) -> bool:
    """Comment author, moderators and admins of the post's community."""
    return (
        comment.author_id == user.id
        or user.role == Role.MODERATOR
        or is_community_admin(db, user, post.community_id)
    )


# --- drafts ---------------------------------------------------------------


def is_coeditor(db: Session, user: User, draft: Draft) -> bool:
    """True if the user has been invited as a co-editor of the draft."""
    return (
        db.scalar(
            select(DraftCoeditor.id).where(
                DraftCoeditor.draft_id == draft.id, DraftCoeditor.user_id == user.id
            )
        )
        is not None
    )


def can_access_draft(db: Session, user: User, draft: Draft) -> bool:
    """Author and co-editors may read a draft and join its live channel."""
    return draft.author_id == user.id or is_coeditor(db, user, draft)


def can_manage_draft(user: User, draft: Draft) -> bool:
    """Only the author invites/removes co-editors, publishes or deletes."""
    return draft.author_id == user.id
