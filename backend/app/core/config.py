"""Application settings loaded from environment variables."""

from functools import lru_cache
from typing import Annotated, List

from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized application configuration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    APP_NAME: str = "MonthlyBankQR"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    APP_BASE_URL: str = "http://localhost:5173"

    # Security & JWT (must be provided via environment variables)
    SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    DATA_ENCRYPTION_KEY: str = ""

    # PostgreSQL connection string (provide credentials via .env)
    DATABASE_URL: str = "postgresql+psycopg://localhost:5432/monthlybankqr"

    # CORS origins
    BACKEND_CORS_ORIGINS: Annotated[List[str], NoDecode] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # Local storage directories
    UPLOAD_DIR: str = "uploads"
    REPORT_DIR: str = "reports"
    QR_DIR: str = "qr_codes"
    MODEL_DIR: str = "models_store"

    # Automatic monthly scheduler
    SCHEDULER_ENABLED: bool = True
    SCHEDULER_POLL_SECONDS: int = 60
    SCHEDULER_DEFAULT_HOUR_IST: int = 6
    SCHEDULER_DEFAULT_MINUTE_IST: int = 0

    # Optional LLM configuration
    LLM_PROVIDER: str = ""
    LLM_API_KEY: str = ""
    LLM_MODEL: str = ""

    # Account Aggregator provider configuration (unconfigured by default)
    AA_PROVIDER: str = ""
    AA_WEBHOOK_SECRET: str = ""

    # Shared Redis store for multi-worker rate limiting (optional in local dev)
    REDIS_URL: str = ""

    # Database connection pool & shared-NAT auth rate-limit tuning
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 30
    AUTH_REGISTER_IP_LIMIT: int = 10
    AUTH_LOGIN_IP_LIMIT: int = 120
    AUTH_LOGIN_ACCOUNT_LIMIT: int = 15

    @field_validator("BACKEND_CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | List[str]) -> List[str]:
        """Support comma-separated CORS origins in environment variables."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    def validate_production_security(self) -> None:
        """Fail fast if insecure defaults are present in production mode."""
        if self.APP_ENV.lower() != "production":
            return
        if len(self.SECRET_KEY) < 32:
            raise RuntimeError("Production SECRET_KEY must be at least 32 characters.")
        if self.DEBUG:
            raise RuntimeError("DEBUG must be False in production.")
        base = self.APP_BASE_URL.strip().lower()
        if not base.startswith("https://") or "localhost" in base or "127.0.0.1" in base:
            raise RuntimeError(
                "Production APP_BASE_URL must use HTTPS and a non-localhost domain."
            )
        if "*" in self.BACKEND_CORS_ORIGINS:
            raise RuntimeError("Wildcard CORS origins are not allowed in production.")
        if self.DATA_ENCRYPTION_KEY.strip():
            from cryptography.fernet import Fernet

            try:
                Fernet(self.DATA_ENCRYPTION_KEY.strip().encode("ascii"))
            except Exception as exc:
                raise RuntimeError(
                    "Invalid DATA_ENCRYPTION_KEY format; expected 32-byte URL-safe base64 Fernet key."
                ) from exc


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
