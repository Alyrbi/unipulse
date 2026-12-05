"""Password hashing (Argon2id) and signed session tokens (JWT, HS256)."""

from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import get_settings
from app.models import User

_hasher = PasswordHasher()  # argon2-cffi defaults to Argon2id

# Verifying against this when the email is unknown keeps login timing similar
# for existing and non-existing accounts.
_DUMMY_HASH = _hasher.hash("unipulse-timing-equaliser")


def hash_password(password: str) -> str:
    """Return an Argon2id hash of ``password``."""
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Check ``password`` against a stored hash; ``None`` hash always fails."""
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and bool(password_hash)
    except (VerificationError, InvalidHashError):
        return False


def create_access_token(user: User) -> str:
    """Sign a token naming the user and their current token version."""
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": user.id,
        "ver": user.token_version,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_access_token(token: str) -> tuple[str, int] | None:
    """Return ``(user_id, token_version)`` or ``None`` for bad/expired tokens."""
    try:
        payload = jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=["HS256"],
            options={"require": ["sub", "exp", "ver"]},
        )
    except jwt.PyJWTError:
        return None
    sub, ver = payload.get("sub"), payload.get("ver")
    if not isinstance(sub, str) or not isinstance(ver, int):
        return None
    return sub, ver
