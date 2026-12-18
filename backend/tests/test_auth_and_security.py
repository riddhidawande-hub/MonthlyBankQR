"""Authentication, JWT security, and user data isolation tests."""

from datetime import timedelta
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.security import create_access_token
from app.db.base import Base
from app.db.session import get_db
import app.models  # noqa: F401
from app.main import app


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    """Provide a TestClient backed by an isolated in-memory SQLite database."""
    monkeypatch.setenv("SECRET_KEY", "test-only-ephemeral-signing-key-32bytes!")
    get_settings.cache_clear()

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
    )
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    get_settings.cache_clear()


def _register(client: TestClient, email: str, password: str, name: str = "Test User"):
    return client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": name, "password": password},
    )


def test_register_and_me_profile(client: TestClient) -> None:
    """User can register, receive a JWT, and fetch /auth/me without password exposure."""
    res = _register(client, "Alice@Example.com", "StrongPass123!", "Alice")
    assert res.status_code == 201
    body = res.json()
    assert "access_token" in body
    assert body["user"]["email"] == "alice@example.com"
    assert "hashed_password" not in body["user"]
    assert "password" not in body["user"]

    me_res = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "alice@example.com"


def test_duplicate_registration_rejected(client: TestClient) -> None:
    """Duplicate email (even with different casing) returns 409 Conflict."""
    first = _register(client, "dup@example.com", "StrongPass123!")
    assert first.status_code == 201

    second = _register(client, "DUP@example.com", "StrongPass123!")
    assert second.status_code == 409


def test_invalid_email_rejected(client: TestClient) -> None:
    """Invalid email format fails Pydantic validation with 422."""
    res = _register(client, "not-an-email", "StrongPass123!")
    assert res.status_code == 422


def test_login_success_and_wrong_password(client: TestClient) -> None:
    """Valid login succeeds; wrong password returns 401 Unauthorized."""
    _register(client, "bob@example.com", "CorrectPass123!")

    bad_res = client.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "WrongPassword!"},
    )
    assert bad_res.status_code == 401

    ok_res = client.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "CorrectPass123!"},
    )
    assert ok_res.status_code == 200
    assert "access_token" in ok_res.json()


def test_logout_revokes_token(client: TestClient) -> None:
    """Logging out revokes the JWT so subsequent protected requests fail with 401."""
    reg = _register(client, "carol@example.com", "StrongPass123!")
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    logout_res = client.post("/api/v1/auth/logout", headers=headers)
    assert logout_res.status_code == 200

    me_after = client.get("/api/v1/auth/me", headers=headers)
    assert me_after.status_code == 401


def test_protected_endpoint_requires_auth_and_rejects_expired_or_invalid_jwt(
    client: TestClient,
) -> None:
    """Unauthenticated, malformed, and expired JWTs are rejected with 401."""
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/payment-sources").status_code == 401

    malformed = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer invalid.jwt.token"},
    )
    assert malformed.status_code == 401

    reg = _register(client, "dave@example.com", "StrongPass123!")
    user_id = reg.json()["user"]["id"]
    expired_token = create_access_token(
        subject=user_id, expires_delta=timedelta(seconds=-5)
    )
    expired_res = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert expired_res.status_code == 401


def test_user_data_isolation_on_payment_sources(client: TestClient) -> None:
    """User B cannot list, view, or delete User A's payment sources."""
    user_a = _register(client, "usera@example.com", "StrongPass123!", "User A").json()
    user_b = _register(client, "userb@example.com", "StrongPass123!", "User B").json()

    headers_a = {"Authorization": f"Bearer {user_a['access_token']}"}
    headers_b = {"Authorization": f"Bearer {user_b['access_token']}"}

    create_res = client.post(
        "/api/v1/payment-sources",
        headers=headers_a,
        json={
            "source_name": "Primary Savings",
            "source_type": "bank_account",
            "institution_name": "Sample Bank",
            "masked_identifier": "****4321",
            "currency": "INR",
        },
    )
    assert create_res.status_code == 201
    source_id = create_res.json()["id"]

    # User B's list must not contain User A's source
    list_b = client.get("/api/v1/payment-sources", headers=headers_b)
    assert list_b.status_code == 200
    assert list_b.json() == []

    # Direct access or deletion by User B must return 403 Forbidden
    get_b = client.get(f"/api/v1/payment-sources/{source_id}", headers=headers_b)
    assert get_b.status_code == 403

    del_b = client.delete(f"/api/v1/payment-sources/{source_id}", headers=headers_b)
    assert del_b.status_code == 403

    # User A can still access and delete their own source
    get_a = client.get(f"/api/v1/payment-sources/{source_id}", headers=headers_a)
    assert get_a.status_code == 200

    del_a = client.delete(f"/api/v1/payment-sources/{source_id}", headers=headers_a)
    assert del_a.status_code == 204
