"""Posts, comments, RSVPs, flags and appeals.

Every handler loads posts through :mod:`app.policies`, so a hand-edited
request (curl, devtools) can never read or change content the audience and
role rules keep from the caller. Hidden posts answer 404 exactly like
missing ones.
"""

import re

from fastapi import APIRouter, Query, status
from sqlalchemy import String, cast, func, or_, select

from app import policies
from app.deps import CurrentUser, DbSession, OptionalUser
from app.errors import AppError, error_responses, forbidden, not_found
from app.models import (
    Appeal,
    Audience,
    Comment,
    CommentStatus,
    Post,
    PostRevision,
    Role,
    Rsvp,
    utcnow,
)
from app.schemas import (
    AppealCreate,
    AppealOut,
    CommentCreate,
    CommentOut,
    FlagCreate,
    FlagResult,
    PostCreate,
    PostList,
    PostOut,
    PostUpdate,
    RevisionOut,
    RsvpOut,
    RsvpRequest,
    UserPublic,
)
from app.services import audit
from app.services import moderation as moderation_service
from app.services import posts as post_service

router = APIRouter(prefix="/api", tags=["posts"])


# --- posts ---------------------------------------------------------------


@router.get("/posts", response_model=PostList, responses=error_responses(401, 403))
def list_posts(
    user: OptionalUser,
    db: DbSession,
    community_id: str | None = None,
    audience: Audience | None = None,
    tag: str | None = Query(default=None, max_length=24),
    q: str | None = Query(default=None, max_length=100),
    events_only: bool = False,
    mine: bool = False,
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
) -> PostList:
    """The feed: published posts the caller may see, newest first.

    **Role:** none; anonymous callers see public posts only (`mine=true` needs a token).

    Anonymous callers see only public posts. ``mine=true`` returns the
    caller's own posts in every moderation state (to follow quarantines and
    appeals).
    """
    if mine:
        if user is None:
            raise AppError(401, "UNAUTHORIZED", "Sign in to see your posts.")
        condition = Post.author_id == user.id
    else:
        condition = policies.visible_posts_clause(db, user)
    query = select(Post).where(condition)
    if community_id:
        query = query.where(Post.community_id == community_id)
    if audience:
        query = query.where(Post.audience == audience)
    if tag:
        slug = re.sub(r"[^a-z0-9-]", "", tag.lower())
        query = query.where(cast(Post.tags, String).like(f'%"{slug}"%'))
    if q:
        pattern = f"%{q}%"
        query = query.where(or_(Post.title.ilike(pattern), Post.body_text.ilike(pattern)))
    if events_only:
        query = query.where(Post.is_event.is_(True))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    posts = db.scalars(query.order_by(Post.created_at.desc()).limit(limit).offset(offset)).all()
    return PostList(items=post_service.serialize_posts(db, user, posts), total=total)


@router.post(
    "/posts",
    response_model=PostOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 403, 404, s404="`NOT_FOUND`: the community does not exist."),
)
def create_post(body: PostCreate, user: CurrentUser, db: DbSession) -> PostOut:
    """Publish a post as the signed-in user.

    **Role:** any signed-in user; the audience rules decide where they may publish.

    Errors: 401, 403 (audience not allowed for this user), 404 (community),
    422 (lengths, tags, dates, empty body after sanitising).
    """
    post = post_service.create_post(db, user, body)
    db.commit()
    return post_service.serialize_post(db, user, post)


@router.get("/posts/{post_id}", response_model=PostOut, responses=error_responses(401, 403, 404))
def get_post(post_id: str, user: OptionalUser, db: DbSession) -> PostOut:
    """One post. 404 if it does not exist *or* the caller may not see it.

    **Role:** none; visibility follows the audience rules.
    """
    return post_service.serialize_post(db, user, post_service.get_visible_post(db, user, post_id))


@router.patch("/posts/{post_id}", response_model=PostOut, responses=error_responses(401, 403, 404))
def update_post(post_id: str, body: PostUpdate, user: CurrentUser, db: DbSession) -> PostOut:
    """Edit your own post; the previous version is kept as a revision.

    **Role:** author of the post.
    """
    post = post_service.get_visible_post(db, user, post_id)
    if not policies.can_edit_post(user, post):
        raise forbidden("Only the author can edit this post.")
    post_service.update_post(db, user, post, body)
    db.commit()
    return post_service.serialize_post(db, user, post)


@router.delete(
    "/posts/{post_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 403, 404),
)
def delete_post(post_id: str, user: CurrentUser, db: DbSession) -> None:
    """Delete a post (author or moderator).

    **Role:** author of the post, or moderator.
    """
    post = post_service.get_visible_post(db, user, post_id)
    if not policies.can_delete_post(user, post):
        raise forbidden("Only the author or a moderator can delete this post.")
    if post.author_id != user.id:
        audit.record(db, user, "post.deleted", "post", post.id, title=post.title)
    db.delete(post)
    db.commit()


@router.get(
    "/posts/{post_id}/revisions",
    response_model=list[RevisionOut],
    responses=error_responses(401, 403, 404),
)
def list_revisions(post_id: str, user: CurrentUser, db: DbSession) -> list[RevisionOut]:
    """Earlier versions of a post (author and moderators).

    **Role:** author of the post, or moderator.
    """
    post = post_service.get_visible_post(db, user, post_id)
    if post.author_id != user.id and user.role != Role.MODERATOR:
        raise forbidden("Only the author or a moderator can see the edit history.")
    rows = db.scalars(
        select(PostRevision)
        .where(PostRevision.post_id == post.id)
        .order_by(PostRevision.created_at.desc())
    )
    return [RevisionOut.model_validate(r) for r in rows]


# --- comments --------------------------------------------------------------


def _comment_out(db, user, comment: Comment, post: Post) -> CommentOut:
    return CommentOut(
        id=comment.id,
        author=UserPublic.model_validate(comment.author),
        body=comment.body if comment.status == CommentStatus.VISIBLE else None,
        status=comment.status,
        created_at=comment.created_at,
        can_remove=user is not None
        and comment.status == CommentStatus.VISIBLE
        and policies.can_remove_comment(db, user, comment, post),
    )


@router.get(
    "/posts/{post_id}/comments",
    response_model=list[CommentOut],
    responses=error_responses(401, 403, 404),
)
def list_comments(post_id: str, user: OptionalUser, db: DbSession) -> list[CommentOut]:
    """Comments on a post the caller may see, oldest first.

    **Role:** none; anyone who can see the post.
    """
    post = post_service.get_visible_post(db, user, post_id)
    rows = db.scalars(
        select(Comment).where(Comment.post_id == post.id).order_by(Comment.created_at)
    )
    return [_comment_out(db, user, c, post) for c in rows]


@router.post(
    "/posts/{post_id}/comments",
    response_model=CommentOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(
        401, 403, 404, 409, s409="`POST_NOT_PUBLISHED`: the post is under moderation."
    ),
)
def add_comment(post_id: str, body: CommentCreate, user: CurrentUser, db: DbSession) -> CommentOut:
    """Comment (plain text, 1–1,000 characters) on a published post you can see.

    **Role:** anyone who can see the post.
    """
    post = post_service.get_visible_post(db, user, post_id)
    if not policies.can_interact(db, user, post):
        raise AppError(409, "POST_NOT_PUBLISHED", "This post is under moderation.")
    comment = Comment(post_id=post.id, author_id=user.id, body=body.body)
    db.add(comment)
    db.commit()
    return _comment_out(db, user, comment, post)


@router.delete(
    "/comments/{comment_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 403, 404),
)
def remove_comment(comment_id: str, user: CurrentUser, db: DbSession) -> None:
    """Remove a comment: its author, a moderator or a community admin.

    **Role:** comment author, moderator, or admin of the post's community.
    """
    comment = db.get(Comment, comment_id)
    post = db.get(Post, comment.post_id) if comment else None
    if comment is None or post is None or not policies.can_view_post(db, user, post):
        raise not_found("Comment")
    if not policies.can_remove_comment(db, user, comment, post):
        raise forbidden("You cannot remove this comment.")
    comment.status = CommentStatus.REMOVED
    if comment.author_id != user.id:
        comment.removed_reason = "Removed by moderation"
        audit.record(db, user, "comment.removed", "comment", comment.id, post_id=post.id)
    db.commit()


# --- RSVPs -----------------------------------------------------------------


def _rsvp_out(db, user, post: Post) -> RsvpOut:
    out = post_service.serialize_post(db, user, post)
    return RsvpOut(my_rsvp=out.my_rsvp, rsvp_counts=out.rsvp_counts)


@router.put(
    "/posts/{post_id}/rsvp",
    response_model=RsvpOut,
    responses=error_responses(401, 403, 404, 409, s409="`POST_NOT_PUBLISHED` or `NOT_AN_EVENT`."),
)
def set_rsvp(post_id: str, body: RsvpRequest, user: CurrentUser, db: DbSession) -> RsvpOut:
    """Answer an event (attending / maybe / declined); replaces an earlier answer.

    **Role:** anyone who can see the post.
    """
    post = post_service.get_visible_post(db, user, post_id)
    if not policies.can_interact(db, user, post):
        raise AppError(409, "POST_NOT_PUBLISHED", "This post is under moderation.")
    if not post.is_event:
        raise AppError(409, "NOT_AN_EVENT", "Only event posts take RSVPs.")
    rsvp = db.scalar(select(Rsvp).where(Rsvp.post_id == post.id, Rsvp.user_id == user.id))
    if rsvp is None:
        db.add(Rsvp(post_id=post.id, user_id=user.id, status=body.status))
    else:
        rsvp.status = body.status
        rsvp.updated_at = utcnow()
    db.commit()
    return _rsvp_out(db, user, post)


@router.delete(
    "/posts/{post_id}/rsvp", response_model=RsvpOut, responses=error_responses(401, 403, 404)
)
def clear_rsvp(post_id: str, user: CurrentUser, db: DbSession) -> RsvpOut:
    """Withdraw your RSVP.

    **Role:** anyone who can see the post.
    """
    post = post_service.get_visible_post(db, user, post_id)
    rsvp = db.scalar(select(Rsvp).where(Rsvp.post_id == post.id, Rsvp.user_id == user.id))
    if rsvp is not None:
        db.delete(rsvp)
        db.commit()
    return _rsvp_out(db, user, post)


# --- flags and appeals -------------------------------------------------------


@router.post(
    "/posts/{post_id}/flags",
    response_model=FlagResult,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(
        401,
        403,
        404,
        409,
        s403="`FORBIDDEN`: you cannot flag your own post.",
        s409="`ALREADY_FLAGGED`.",
    ),
)
def flag_post(post_id: str, body: FlagCreate, user: CurrentUser, db: DbSession) -> FlagResult:
    """Report a post. The third distinct open flag quarantines it.

    **Role:** anyone who can see the post, except its author.

    Errors: 403 own post, 404 hidden/missing, 409 ``ALREADY_FLAGGED``.
    """
    post = post_service.get_visible_post(db, user, post_id)
    flag = moderation_service.flag_post(db, user, post, body)
    db.commit()
    return FlagResult(flag_id=flag.id, post_status=post.status)


@router.post(
    "/posts/{post_id}/appeals",
    response_model=AppealOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(
        401,
        403,
        404,
        409,
        s409=(
            "`NOT_MODERATED`, `APPEAL_WINDOW_CLOSED`, `APPEAL_PENDING` or `APPEAL_ALREADY_DECIDED`."
        ),
    ),
)
def appeal_post(post_id: str, body: AppealCreate, user: CurrentUser, db: DbSession) -> AppealOut:
    """Author appeals a quarantine or removal within 7 days.

    **Role:** author of the post.
    """
    post = post_service.get_visible_post(db, user, post_id)
    appeal = moderation_service.submit_appeal(db, user, post, body)
    db.commit()
    return AppealOut.model_validate(appeal)


@router.get("/appeals/mine", response_model=list[AppealOut], responses=error_responses(401, 403))
def my_appeals(user: CurrentUser, db: DbSession) -> list[AppealOut]:
    """The caller's appeals, newest first.

    **Role:** any signed-in user.
    """
    rows = db.scalars(
        select(Appeal).where(Appeal.author_id == user.id).order_by(Appeal.created_at.desc())
    )
    return [AppealOut.model_validate(a) for a in rows]
