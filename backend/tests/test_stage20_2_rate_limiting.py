"""Stage 20.2: Shared Redis rate limiting across QR verify, bank connections, assistant, and reports."""

import uuid

from fastapi.testclient import TestClient
import pytest

from app.core.config import get_settings
from app.core.rate_limit import _redis_clients, reset_local_rate_limits
from app.db.session import check_database_connection
from app.main import app


class _SharedPipe:
    def __init__(self, store: dict[str, dict[str, int]]) -> None:
        self._store = store
        self._ops: list[tuple] = []

    def zremrangebyscore(self, key: str, lo: int, hi: int) -> "_SharedPipe":
        self._ops.append(("zrem", key, lo, hi))
        return self

    def zcard(self, key: str) -> "_SharedPipe":
        self._ops.append(("zcard", key))
        return self

    def zadd(self, key: str, mapping: dict[str, int]) -> "_SharedPipe":
        self._ops.append(("zadd", key, mapping))
        return self

    def expire(self, key: str, ttl: int) -> "_SharedPipe":
        self._ops.append(("expire", key, ttl))
        return self

    def execute(self) -> list[int]:
        out: list[int] = []
        for op in self._ops:
            kind, key = op[0], op[1]
            bucket = self._store.setdefault(key, {})
            if kind == "zrem":
                for m in [k for k, s in bucket.items() if op[2] <= s <= op[3]]:
                    del bucket[m]
                out.append(0)
            elif kind == "zcard":
                out.append(len(bucket))
            elif kind == "zadd":
                bucket.update(op[2])
                out.append(len(op[2]))
            elif kind == "expire":
                out.append(1)
        self._ops.clear()
        return out


class _SharedRedis:
    def __init__(self, store: dict[str, dict[str, int]]) -> None:
        self._store = store

    def pipeline(self) -> _SharedPipe:
        return _SharedPipe(self._store)


class _BrokenRedis:
    def pipeline(self):
        raise ConnectionError("Redis unreachable")


def test_qr_verify_uses_shared_redis_and_fails_closed_in_prod(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Public /qr/verify uses shared Redis store across workers and returns 503 if Redis fails in prod."""
    if not check_database_connection():
        pytest.skip("PostgreSQL not reachable")

    reset_local_rate_limits()
    store: dict[str, dict[str, int]] = {}
    url = "redis://stage20-2-shared:6379/0"
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    monkeypatch.setenv("REDIS_URL", url)
    get_settings.cache_clear()

    try:
        _redis_clients[url] = _SharedRedis(store)  # type: ignore[assignment]
        client = TestClient(app)
        ip = f"198.51.100.{uuid.uuid4().int % 200 + 1}"

        # 30 calls allowed under shared Redis key rl:qr_verify:<ip>; 31st returns 429
        for _ in range(30):
            resp = client.get(
                "/api/v1/qr/verify/nonexistent_token_value",
                headers={"X-Forwarded-For": ip},
            )
            assert resp.status_code == 200
        blocked = client.get(
            "/api/v1/qr/verify/nonexistent_token_value",
            headers={"X-Forwarded-For": ip},
        )
        assert blocked.status_code == 429
        assert f"rl:qr_verify:{ip}" in store

        # If Redis fails in production, fail closed with HTTP 503
        _redis_clients[url] = _BrokenRedis()  # type: ignore[assignment]
        monkeypatch.setenv("APP_ENV", "production")
        get_settings.cache_clear()
        prod_err = client.get(
            "/api/v1/qr/verify/nonexistent_token_value",
            headers={"X-Forwarded-For": ip},
        )
        assert prod_err.status_code == 503
    finally:
        _redis_clients.pop(url, None)
        monkeypatch.delenv("REDIS_URL", raising=False)
        monkeypatch.delenv("APP_ENV", raising=False)
        monkeypatch.delenv("SCHEDULER_ENABLED", raising=False)
        get_settings.cache_clear()


def test_assistant_and_reports_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    """Heavy AI assistant and PDF report generation endpoints enforce per-user 429 limits."""
    if not check_database_connection():
        pytest.skip("PostgreSQL not reachable")

    reset_local_rate_limits()
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    get_settings.cache_clear()

    client = TestClient(app)
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"rl20_2_{uuid.uuid4().hex[:8]}@example.com",
            "full_name": "Stage20_2 RL User",
            "password": "StrongPassword123!",
            "default_currency": "INR",
        },
        headers={"X-Forwarded-For": f"192.0.2.{uuid.uuid4().int % 200 + 1}"},
    )
    assert reg.status_code == 201
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Assistant limit: 30 / 60s -> 31st returns 429
    for _ in range(30):
        resp = client.post(
            "/api/v1/assistant/ask",
            json={"question": "How much did I spend?"},
            headers=headers,
        )
        assert resp.status_code == 200
    assert (
        client.post(
            "/api/v1/assistant/ask",
            json={"question": "How much did I spend?"},
            headers=headers,
        ).status_code
        == 429
    )

    # Reports limit: 15 / 60s -> 16th returns 429
    for _ in range(15):
        resp = client.post(
            "/api/v1/reports/generate",
            json={"month": "2026-05"},
            headers=headers,
        )
        assert resp.status_code == 201
    assert (
        client.post(
            "/api/v1/reports/generate",
            json={"month": "2026-05"},
            headers=headers,
        ).status_code
        == 429
    )

    monkeypatch.delenv("SCHEDULER_ENABLED", raising=False)
    get_settings.cache_clear()
