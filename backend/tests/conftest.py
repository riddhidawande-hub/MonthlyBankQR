"""Shared pytest fixtures for MonthlyBankQR backend test suite."""

import pytest

from app.core.rate_limit import reset_local_rate_limits


@pytest.fixture(autouse=True)
def _clear_rate_limit_buckets() -> None:
    """Ensure rate-limit buckets do not leak across independent test cases."""
    reset_local_rate_limits()
