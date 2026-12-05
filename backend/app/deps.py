"""FastAPI dependencies that establish who is making a request.

Identity always comes from the signed token, and the user row is reloaded on
every request, so a suspension, role change or logout applies immediately.
Request bodies and headers can never choose the acting user.
"""

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError
from app.models import Role, User
from app.security import decode_access_token

DbSession = Annotated[Session, Depends(get_db)]

# Declares the "Authorization: Bearer <token>" scheme in the OpenAPI document
# (and the Authorize button on /docs). auto_error=False lets us return our own
# error format instead of FastAPI's default.
bearer_scheme = HTTPBearer(
    auto_error=False,
    description="Session token from `POST /api/auth/login`.",
)
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]


def user_from_token(db: Session, token: str) -> User:
    """Resolve a bearer token to an active user or raise 401/403."""
    decoded = decode_access_token(token)
    if decoded is None:
        raise AppError(401, "UNAUTHORIZED", "Your session is invalid or has expired.")
    user_id, version = decoded
    user = db.get(User, user_id)
    if user is None or user.token_version != version:
        raise AppError(401, "UNAUTHORIZED", "Your session is invalid or has expired.")
    if user.is_suspended:
        raise AppError(403, "ACCOUNT_SUSPENDED", "This account is suspended.")
    return user


def get_optional_user(db: DbSession, credentials: Credentials) -> User | None:
    """The signed-in user, or ``None`` for anonymous requests.

    A token that is present but invalid is still rejected rather than being
    silently treated as anonymous.
    """
    if credentials is None:
        return None
    return user_from_token(db, credentials.credentials)


def get_current_user(db: DbSession, credentials: Credentials) -> User:
    """The signed-in user; anonymous requests get 401."""
    if credentials is None:
        raise AppError(401, "UNAUTHORIZED", "Sign in to continue.")
    return user_from_token(db, credentials.credentials)


def require_moderator(user: Annotated[User, Depends(get_current_user)]) -> User:
    """The signed-in user, who must hold the moderator role."""
    if user.role != Role.MODERATOR:
        raise AppError(403, "FORBIDDEN", "Only moderators can do this.")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
OptionalUser = Annotated[User | None, Depends(get_optional_user)]
Moderator = Annotated[User, Depends(require_moderator)]
