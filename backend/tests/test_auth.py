"""Identity: sign-in, tokens, logout, suspension and the error format."""

from app.models import Role
from tests.conftest import PASSWORD


def test_login_returns_token_and_profile(client, make):
    user = make.user()
    response = client.post("/api/auth/login", json={"email": user.email, "password": PASSWORD})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == user.email
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json()["id"] == user.id


def test_wrong_password_uses_shared_error_format(client, make):
    user = make.user()
    response = client.post("/api/auth/login", json={"email": user.email, "password": "nope"})
    assert response.status_code == 401
    assert response.json() == {
        "error_code": "INVALID_CREDENTIALS",
        "message": "Email or password is incorrect.",
        "details": {},
    }


def test_passwords_are_stored_as_argon2id_hashes(make):
    user = make.user()
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash


def test_requests_without_or_with_forged_token_are_rejected(client, make):
    assert client.get("/api/auth/me").status_code == 401
    forged = {"Authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.bad"}
    response = client.get("/api/auth/me", headers=forged)
    assert response.status_code == 401
    assert response.json()["error_code"] == "UNAUTHORIZED"


def test_logout_invalidates_existing_tokens(client, make, auth):
    user = make.user()
    headers = auth(user)
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_suspended_user_cannot_sign_in_or_use_old_token(client, make, auth, db):
    user = make.user()
    moderator = make.user(Role.MODERATOR)
    old_headers = auth(user)
    response = client.post(
        f"/api/moderation/users/{user.id}/suspend",
        json={"reason": "Spamming the feed"},
        headers=auth(moderator),
    )
    assert response.status_code == 200
    assert client.get("/api/auth/me", headers=old_headers).status_code == 401
    login = client.post("/api/auth/login", json={"email": user.email, "password": PASSWORD})
    assert login.status_code == 403
    assert login.json()["error_code"] == "ACCOUNT_SUSPENDED"


def test_register_only_accepts_campus_email_and_creates_students(client):
    outsider = client.post(
        "/api/auth/register",
        json={"email": "x@gmail.com", "name": "Out Sider", "password": "long-enough-pw"},
    )
    assert outsider.status_code == 422
    ok = client.post(
        "/api/auth/register",
        json={"email": "new@unipulse.example", "name": "New Student", "password": "long-enough-pw"},
    )
    assert ok.status_code == 201
    assert ok.json()["user"]["role"] == "student"


def test_login_is_rate_limited(client, make):
    user = make.user()
    codes = [
        client.post("/api/auth/login", json={"email": user.email, "password": "x"}).status_code
        for _ in range(12)
    ]
    assert codes[-1] == 429


def test_validation_errors_list_the_fields(client):
    response = client.post("/api/auth/login", json={"email": "not-an-email"})
    assert response.status_code == 422
    body = response.json()
    assert body["error_code"] == "VALIDATION_ERROR"
    assert {f["field"] for f in body["details"]["fields"]} >= {"email", "password"}
