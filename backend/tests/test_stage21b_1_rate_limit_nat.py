"""Stage 21B.1: Shared college NAT dual-layer login rate-limit verification."""

import uuid

from fastapi.testclient import TestClient
import pytest

from app.core.rate_limit import reset_local_rate_limits
from app.db.session import check_database_connection
from app.main import app


def test_college_nat_dual_layer_login_rate_limiting() -> None:
    """Multiple distinct students behind one NAT IP can log in, while brute-forcing one email triggers 429."""
    if not check_database_connection():
        pytest.skip("PostgreSQL not reachable")

    reset_local_rate_limits()
    client = TestClient(app)
    shared_nat_ip = {"X-Forwarded-For": f"203.0.113.{uuid.uuid4().int % 200 + 1}"}

    # 20 distinct student emails behind the same NAT IP succeed (would have failed under 15/IP single-key limit)
    for idx in range(20):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": f"student_{idx}@campus.edu", "password": "WrongPassword1!"},
            headers=shared_nat_ip,
        )
        assert resp.status_code == 401

    # Brute-forcing a single email from the same NAT IP triggers 429 on the 16th attempt
    target_email = f"victim_{uuid.uuid4().hex[:6]}@campus.edu"
    for _ in range(15):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": target_email, "password": "WrongPassword1!"},
            headers=shared_nat_ip,
        )
        assert resp.status_code == 401

    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": target_email, "password": "WrongPassword1!"},
        headers=shared_nat_ip,
    )
    assert blocked.status_code == 429
