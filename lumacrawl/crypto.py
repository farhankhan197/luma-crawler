"""Field encryption and secret masking utilities using Fernet (Spec 007 / REQ-007-04)."""

import base64
import logging

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.db import models

logger = logging.getLogger(__name__)


def get_encryption_key(key=None) -> bytes:
    """Return active Fernet key as bytes, reading from settings if not supplied."""
    raw_key = key or getattr(settings, "FIELD_ENCRYPTION_KEY", None)
    if not raw_key:
        # Fallback for local development or tests if not explicitly set
        raw_key = getattr(settings, "SECRET_KEY", "fallback_secret_key_32_bytes_long_12345")
        # Ensure it is a valid 32-byte urlsafe base64 string
        raw_key = base64.urlsafe_b64encode(raw_key.encode("utf-8")[:32].ljust(32, b"0"))
    if isinstance(raw_key, str):
        raw_key = raw_key.encode("utf-8")
    return raw_key


def encrypt_token(plain_text: str, key=None) -> str:
    """Encrypt plaintext string using Fernet, returning urlsafe base64 ciphertext string."""
    if not plain_text:
        return ""
    f = Fernet(get_encryption_key(key))
    return f.encrypt(plain_text.encode("utf-8")).decode("utf-8")


def decrypt_token(cipher_text: str, key=None) -> str:
    """Decrypt Fernet ciphertext string, returning decrypted plaintext string."""
    if not cipher_text:
        return ""
    f = Fernet(get_encryption_key(key))
    try:
        return f.decrypt(cipher_text.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        logger.error("Failed to decrypt token: invalid key or corrupted ciphertext.")
        raise


def mask_secret(secret: str, unmasked_start: int = 4, unmasked_end: int = 4) -> str:
    """Mask a secret string for safe display in views and logs."""
    if not secret:
        return ""
    if len(secret) <= unmasked_start + unmasked_end:
        return "********"
    return f"{secret[:unmasked_start]}...{secret[-unmasked_end:]}"


class EncryptedTextField(models.TextField):
    """A Django model TextField that automatically encrypts values on write and decrypts on read."""

    def from_db_value(self, value, expression, connection):
        if value is None or value == "":
            return value
        try:
            return decrypt_token(value)
        except Exception:
            # If not decryptable (e.g. already plain or bad key in test), return as-is
            return value

    def to_python(self, value):
        if value is None or value == "":
            return value
        return value

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value is None or value == "":
            return value
        # Don't re-encrypt if already encrypted
        if isinstance(value, str) and value.startswith("gAAAAA"):
            return value
        return encrypt_token(value)
