"""User lookup, used when inviting co-editors or community members."""

from fastapi import APIRouter, Query
from sqlalchemy import or_, select

from app.deps import CurrentUser, DbSession
from app.errors import error_responses
from app.models import User
from app.schemas import UserLookup

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("", response_model=list[UserLookup], responses=error_responses(401, 403))
def search_users(
    _: CurrentUser,
    db: DbSession,
    q: str = Query(min_length=2, max_length=100, description="Part of a name or email"),
) -> list[UserLookup]:
    """Find up to 10 active users by name or email (signed-in users only).

    **Role:** any signed-in user.
    """
    pattern = f"%{q.lower()}%"
    users = db.scalars(
        select(User)
        .where(User.is_suspended.is_(False))
        .where(or_(User.email.ilike(pattern), User.name.ilike(pattern)))
        .order_by(User.name)
        .limit(10)
    )
    return [UserLookup.model_validate(u) for u in users]
