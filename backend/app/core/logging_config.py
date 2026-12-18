"""Sanitized application logging configuration and sensitive-data redaction."""

from __future__ import annotations

import logging
import re

_JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{12,}")
_KV_SECRET_RE = re.compile(
    r"(?i)\b(password|passwd|secret_key|secret|api_key|access_token|refresh_token|authorization|token)\b\s*([:=])\s*([^\s,;\"']+)"
)
_DB_URI_RE = re.compile(r"(postgresql(?:\+\w+)?://[^:\s]+:)([^@\s]+)(@)")
_UPI_VPA_RE = re.compile(r"\b[a-zA-Z0-9._-]{2,}@(?:ok\w+|ybl|ibl|axl|paytm|upi|sbi|hdfcbank|icici)\b", re.IGNORECASE)
_LONG_DIGITS_RE = re.compile(r"\b\d{10,19}\b")


def sanitize_log_text(text: str) -> str:
    """Redact passwords, JWTs, API keys, DB credentials, UPI VPAs, and account numbers."""
    if not text:
        return text
    cleaned = _DB_URI_RE.sub(r"\1[REDACTED]\3", text)
    cleaned = _JWT_RE.sub("[REDACTED_JWT]", cleaned)
    cleaned = _BEARER_RE.sub(r"\1[REDACTED_TOKEN]", cleaned)
    cleaned = _KV_SECRET_RE.sub(r"\1\2[REDACTED]", cleaned)
    cleaned = _UPI_VPA_RE.sub("[REDACTED_VPA]", cleaned)
    cleaned = _LONG_DIGITS_RE.sub("[REDACTED_NUMBER]", cleaned)
    return cleaned


class SensitiveDataFilter(logging.Filter):
    """Logging filter that sanitizes formatted log messages before emission."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        record.msg = sanitize_log_text(rendered)
        record.args = ()
        if record.exc_info:
            record.exc_text = None
        return True


def configure_logging(level: int = logging.INFO) -> None:
    """Configure root and application loggers with sensitive-data filtering."""
    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        )
        root.addHandler(handler)
    root.setLevel(level)

    filt = SensitiveDataFilter()
    for handler in root.handlers:
        if not any(isinstance(f, SensitiveDataFilter) for f in handler.filters):
            handler.addFilter(filt)
