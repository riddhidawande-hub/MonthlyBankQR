"""Symmetric encryption at rest for external provider tokens using Fernet (AES-128-CBC + HMAC-SHA256)."""

from __future__ import annotations

from typing import Optional

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


def generate_encryption_key() -> str:
    """Generate a URL-safe base64-encoded 32-byte Fernet key."""
    return Fernet.generate_key().decode("ascii")


def _get_fernet() -> Fernet:
    key = get_settings().DATA_ENCRYPTION_KEY.strip()
    if not key:
        raise RuntimeError(
            "DATA_ENCRYPTION_KEY is not configured. Refusing to store or read provider tokens."
        )
    try:
        return Fernet(key.encode("ascii"))
    except Exception as exc:
        raise RuntimeError("Invalid DATA_ENCRYPTION_KEY format; expected 32-byte URL-safe base64 Fernet key.") from exc


def validate_encryption_ready(*, required: bool = False) -> bool:
    """Validate that DATA_ENCRYPTION_KEY is a valid Fernet key."""
    key = get_settings().DATA_ENCRYPTION_KEY.strip()
    if not key:
        if required:
            raise RuntimeError(
                "DATA_ENCRYPTION_KEY is required before storing external provider tokens."
            )
        return False
    _get_fernet()
    return True


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a sensitive token or credential blob for database storage."""
    if not plaintext:
        raise ValueError("Cannot encrypt an empty secret.")
    fernet = _get_fernet()
    return fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt a stored ciphertext blob using DATA_ENCRYPTION_KEY."""
    if not ciphertext:
        raise ValueError("Cannot decrypt an empty ciphertext.")
    fernet = _get_fernet()
    try:
        return fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("Failed to decrypt stored token (invalid key or corrupted ciphertext).") from exc


def mask_secret(_value: Optional[str]) -> str:
    """Never expose tokens in logs or API responses."""
    return "[REDACTED]"
