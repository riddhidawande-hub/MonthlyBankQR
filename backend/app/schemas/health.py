"""Health check response schema."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """API and database readiness status."""

    status: str
    app_name: str
    environment: str
    database_connected: bool
