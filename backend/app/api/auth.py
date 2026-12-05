"""Identity endpoints: sign in, register, sign out, current user."""

from fastapi import APIRouter, Request, status
from sqlalchemy import func, select

from app.config import get_settings
from app.deps import CurrentUser, DbSession
from app.errors import AppError, error_responses
from app.models import Role, User
from app.schemas import LoginRequest, RegisterRequest, TokenResponse, UserMe
from app.security import create_access_token, hash_password, verify_password
from app.services.rate_limit import RateLimiter

router = APIRouter(prefix="/api/auth", tags=["auth"])

CAMPUS_EMAIL_DOMAIN = "unipulse.example"  # fictional university domain
login_limiter = RateLimiter(get_settings().login_attempts_per_minute)


@router.post(
    "/login",
    response_model=TokenResponse,
    responses=error_responses(
        401,
        403,
        429,
        s401="`INVALID_CREDENTIALS`: wrong email or password.",
        s403="`ACCOUNT_SUSPENDED`.",
    ),
)
def login(body: LoginRequest, request: Request, db: DbSession) -> TokenResponse:
    """Exchange email and password for a session token.

    **Role:** none (public endpoint).

    Errors: 401 ``INVALID_CREDENTIALS``, 403 ``ACCOUNT_SUSPENDED``,
    429 ``RATE_LIMITED`` after too many attempts per minute.
    """
    client = request.client.host if request.client else "unknown"
    if not login_limiter.hit(f"{client}:{body.email.lower()}"):
        raise AppError(429, "RATE_LIMITED", "Too many sign-in attempts. Wait a minute.")
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if not verify_password(user.password_hash if user else None, body.password):
        raise AppError(401, "INVALID_CREDENTIALS", "Email or password is incorrect.")
    if user.is_suspended:
        raise AppError(403, "ACCOUNT_SUSPENDED", "This account is suspended.")
    return TokenResponse(access_token=create_access_token(user), user=UserMe.model_validate(user))


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(409, s409="`EMAIL_TAKEN`."),
)
def register(body: RegisterRequest, db: DbSession) -> TokenResponse:
    """Create a student account for a campus email address.

    **Role:** none (public endpoint).

    Only ``@unipulse.example`` addresses are accepted (open registration for
    outsiders is out of scope); the role is always ``student``.
    Errors: 422 ``VALIDATION_ERROR``, 409 ``EMAIL_TAKEN``.
    """
    email = body.email.lower()
    if not email.endswith("@" + CAMPUS_EMAIL_DOMAIN):
        raise AppError(
            422, "VALIDATION_ERROR", f"Use your @{CAMPUS_EMAIL_DOMAIN} campus email address."
        )
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise AppError(409, "EMAIL_TAKEN", "An account with this email already exists.")
    user = User(
        email=email,
        name=body.name,
        password_hash=hash_password(body.password),
        role=Role.STUDENT,
        department=body.department,
    )
    db.add(user)
    db.commit()
    return TokenResponse(access_token=create_access_token(user), user=UserMe.model_validate(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, responses=error_responses(401, 403))
def logout(user: CurrentUser, db: DbSession) -> None:
    """Invalidate every token issued to the current user so far.

    **Role:** any signed-in user.
    """
    user.token_version += 1
    db.commit()


@router.get("/me", response_model=UserMe, responses=error_responses(401, 403))
def me(user: CurrentUser) -> UserMe:
    """Return the signed-in user's profile.

    **Role:** any signed-in user.
    """
    return UserMe.model_validate(user)
