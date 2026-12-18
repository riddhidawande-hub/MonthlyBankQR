"""Stage 20.1: Shared rate limiting and production encryption config tests."""

import uuid

from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings, get_settings
from app.core.encryption import validate_encryption_ready
from app.core.rate_limit import (
    _redis_clients,
    enforce_rate_limit,
    reset_local_rate_limits,
)
from app.db.session import check_database_connection
from app.main import app


class _FakePipeline:
    def __init__(self, store: dict[str, dict[str, int]]) -> None:
        self._store = store
        self._ops: list[tuple] = []

    def zremrangebyscore(self, key: str, min_score: int, max_score: int) -> "_FakePipeline":
        self._ops.append(("zrem", key, min_score, max_score))
        return self

    def zcard(self, key: str) -> "_FakePipeline":
        self._ops.append(("zcard", key))
        return self

    def zadd(self, key: str, mapping: dict[str, int]) -> "_FakePipeline":
        self._ops.append(("zadd", key, mapping))
        return self

    def expire(self, key: str, ttl: int) -> "_FakePipeline":
        self._ops.append(("expire", key, ttl))
        return self

    def execute(self) -> list[int]:
        results: list[int] = []
        for op in self._ops:
            kind = op[0]
            key = op[1]
            bucket = self._store.setdefault(key, {})
            if kind == "zrem":
                _, _, lo, hi = op
                removed = [m for m, s in bucket.items() if lo <= s <= hi]
                for m in removed:
                    del bucket[m]
                results.append(len(removed))
            elif kind == "zcard":
                results.append(len(bucket))
            elif kind == "zadd":
                bucket.update(op[2])
                results.append(len(op[2]))
            elif kind == "expire":
                results.append(1)
        self._ops.clear()
        return results


class _FakeRedisClient:
    def __init__(self, shared_store: dict[str, dict[str, int]]) -> None:
        self._store = shared_store

    def pipeline(self) -> _FakePipeline:
        return _FakePipeline(self._store)


def test_shared_redis_rate_limiter_across_multiple_workers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two simulated worker processes sharing Redis enforce a combined limit."""
    shared_store: dict[str, dict[str, int]] = {}
    worker_a = _FakeRedisClient(shared_store)
    worker_b = _FakeRedisClient(shared_store)

    monkeypatch.setenv("REDIS_URL", "redis://fake-redis:6379/0")
    get_settings.cache_clear()

    try:
        _redis_clients["redis://fake-redis:6379/0"] = worker_a  # type: ignore[assignment]
        enforce_rate_limit("auth_login", "203.0.113.10", max_requests=2, window_seconds=60)

        # Simulate second worker process hitting the same Redis key
        _redis_clients["redis://fake-redis:6379/0"] = worker_b  # type: ignore[assignment]
        enforce_rate_limit("auth_login", "203.0.113.10", max_requests=2, window_seconds=60)

        with pytest.raises(HTTPException) as exc_info:
            enforce_rate_limit("auth_login", "203.0.113.10", max_requests=2, window_seconds=60)
        assert exc_info.value.status_code == 429
        assert exc_info.value.headers is not None
        assert exc_info.value.headers.get("Retry-After") == "60"
    finally:
        _redis_clients.pop("redis://fake-redis:6379/0", None)
        monkeypatch.delenv("REDIS_URL", raising=False)
        get_settings.cache_clear()


def test_auth_and_upload_endpoints_rate_limiting() -> None:
    """Verify 429 responses on login, register, and statement upload endpoints."""
    if not check_database_connection():
        pytest.skip("PostgreSQL not reachable")

    reset_local_rate_limits()
    client = TestClient(app)

    # 1. Login rate limit (15 / 60s)
    ip_login = {"X-Forwarded-For": f"198.51.100.{uuid.uuid4().int % 200 + 1}"}
    for _ in range(15):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": "nonexistent@example.com", "password": "WrongPassword1!"},
            headers=ip_login,
        )
        assert resp.status_code == 401
    blocked_login = client.post(
        "/api/v1/auth/login",
        json={"email": "nonexistent@example.com", "password": "WrongPassword1!"},
        headers=ip_login,
    )
    assert blocked_login.status_code == 429
    assert "Retry-After" in blocked_login.headers

    # 2. Register rate limit (10 / 60s)
    ip_reg = {"X-Forwarded-For": f"192.0.2.{uuid.uuid4().int % 200 + 1}"}
    for idx in range(10):
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"rl_{uuid.uuid4().hex[:8]}_{idx}@example.com",
                "full_name": "Rate Limit User",
                "password": "StrongPassword123!",
                "default_currency": "INR",
            },
            headers=ip_reg,
        )
        assert resp.status_code == 201
    blocked_reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"rl_{uuid.uuid4().hex[:8]}_over@example.com",
            "full_name": "Rate Limit User",
            "password": "StrongPassword123!",
            "default_currency": "INR",
        },
        headers=ip_reg,
    )
    assert blocked_reg.status_code == 429

    # 3. Statement upload rate limit (20 / 60s per authenticated user)
    reg_upload = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"rl_upload_{uuid.uuid4().hex[:8]}@example.com",
            "full_name": "Upload RL User",
            "password": "StrongPassword123!",
            "default_currency": "INR",
        },
        headers={"X-Forwarded-For": "203.0.113.55"},
    )
    assert reg_upload.status_code == 201
    token = reg_upload.json()["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    for _ in range(20):
        resp = client.post(
            "/api/v1/statements/upload",
            files={"file": ("bad.txt", b"invalid", "text/plain")},
            headers=auth_headers,
        )
        assert resp.status_code == 400
    blocked_upload = client.post(
        "/api/v1/statements/upload",
        files={"file": ("bad.txt", b"invalid", "text/plain")},
        headers=auth_headers,
    )
    assert blocked_upload.status_code == 429


def test_production_encryption_key_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing or malformed DATA_ENCRYPTION_KEY fails safely; valid Fernet key passes."""
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="DATA_ENCRYPTION_KEY"):
        validate_encryption_ready(required=True)

    with pytest.raises(RuntimeError, match="Invalid DATA_ENCRYPTION_KEY"):
        Settings(
            APP_ENV="production",
            SECRET_KEY="a" * 32,
            DEBUG=False,
            APP_BASE_URL="https://finance.example.com",
            BACKEND_CORS_ORIGINS=["https://finance.example.com"],
            DATA_ENCRYPTION_KEY="not-a-valid-fernet-key",
        ).validate_production_security()

    valid_key = Fernet.generate_key().decode("ascii")
    monkeypatch.setenv("DATA_ENCRYPTION_KEY", valid_key)
    get_settings.cache_clear()
    assert validate_encryption_ready(required=True) is True
    monkeypatch.delenv("DATA_ENCRYPTION_KEY", raising=False)
    get_settings.cache_clear()


def test_redis_unavailable_fails_closed_in_production_and_falls_back_in_dev(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Production never silently disables protection when Redis fails; dev falls back."""

    class _FailingRedisClient:
        def pipeline(self):
            raise ConnectionError("Redis unreachable")

    reset_local_rate_limits()
    fake_url = "redis://broken-redis:6379/0"
    _redis_clients[fake_url] = _FailingRedisClient()  # type: ignore[assignment]
    try:
        # 1. Production with failing Redis -> fail closed (503)
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("REDIS_URL", fake_url)
        get_settings.cache_clear()
        with pytest.raises(HTTPException) as prod_err:
            enforce_rate_limit("auth_login", "198.51.100.77", max_requests=5, window_seconds=60)
        assert prod_err.value.status_code == 503

        # 2. Production with empty REDIS_URL -> fail closed (503)
        monkeypatch.setenv("REDIS_URL", "")
        get_settings.cache_clear()
        with pytest.raises(HTTPException) as prod_empty_err:
            enforce_rate_limit("auth_login", "198.51.100.77", max_requests=5, window_seconds=60)
        assert prod_empty_err.value.status_code == 503

        # 3. Development with failing Redis -> safe in-memory fallback (429 on limit+1)
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("REDIS_URL", fake_url)
        get_settings.cache_clear()
        enforce_rate_limit("auth_login", "198.51.100.77", max_requests=1, window_seconds=60)
        with pytest.raises(HTTPException) as dev_limit_err:
            enforce_rate_limit("auth_login", "198.51.100.77", max_requests=1, window_seconds=60)
        assert dev_limit_err.value.status_code == 429
    finally:
        _redis_clients.pop(fake_url, None)
        monkeypatch.delenv("REDIS_URL", raising=False)
        monkeypatch.delenv("APP_ENV", raising=False)
        get_settings.cache_clear()

