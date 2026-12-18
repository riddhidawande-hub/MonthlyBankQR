"""Initial backend verification tests (health endpoint & SQLAlchemy model registration)."""

from fastapi.testclient import TestClient

from app.db.base import Base
import app.models  # noqa: F401
from app.main import app


def test_root_endpoint() -> None:
    """Verify root endpoint returns running status."""
    client = TestClient(app)
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["app"] == "MonthlyBankQR"
    assert data["status"] == "running"


def test_health_endpoint_structure() -> None:
    """Verify health endpoint returns expected JSON shape."""
    client = TestClient(app)
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "database_connected" in data
    assert isinstance(data["database_connected"], bool)


def test_all_expected_tables_registered() -> None:
    """Verify all 9 required SQLAlchemy tables are registered in metadata."""
    expected_tables = {
        "users",
        "transactions",
        "statements",
        "payment_sources",
        "budgets",
        "reports",
        "qr_tokens",
        "spending_insights",
        "scheduling_configurations",
    }
    assert expected_tables.issubset(set(Base.metadata.tables.keys()))
