"""Tests for Spec 007: Token encryption, masking, and key rotation (REQ-007-04, AC-007-04)."""

import pytest
from cryptography.fernet import Fernet
from django.core.management import call_command
from django.db import connection

from accounts.models import InstagramPage
from lumacrawl.crypto import decrypt_token, encrypt_token, mask_secret


@pytest.fixture
def fernet_key():
    return Fernet.generate_key().decode()


@pytest.mark.django_db
def test_encrypted_field_ciphertext_in_database(settings, fernet_key):
    """AC-007-04: When inspected in DB directly, value is ciphertext and not plaintext."""
    settings.FIELD_ENCRYPTION_KEY = fernet_key
    raw_token = "mock_fake_instagram_long_lived_token_secret"

    page = InstagramPage.objects.create(
        name="Crypto Test Page",
        slug="crypto-test-page",
        encrypted_token=encrypt_token(raw_token, key=fernet_key),
    )

    # Direct raw SQL query to verify ciphertext in DB
    with connection.cursor() as cursor:
        cursor.execute("SELECT encrypted_token FROM accounts_instagrampage WHERE id = %s", [page.id])
        row = cursor.fetchone()
        stored_raw = row[0]

    assert stored_raw != raw_token
    assert stored_raw.startswith("gAAAAA")  # Fernet signature
    assert raw_token not in stored_raw

    # Decrypting recovers original token
    decrypted = decrypt_token(stored_raw, key=fernet_key)
    assert decrypted == raw_token


@pytest.mark.django_db
def test_mask_secret_helper():
    """Secrets must be masked in string representations and views."""
    assert mask_secret("mock_secret_long_value") == "mock...alue"
    assert mask_secret("short") == "********"
    assert mask_secret("") == ""


@pytest.mark.django_db
def test_key_rotation_command(settings, fernet_key, monkeypatch):
    """manage.py rotate_encryption_key re-encrypts tokens from old key to new key via env vars."""
    settings.FIELD_ENCRYPTION_KEY = fernet_key
    new_key = Fernet.generate_key().decode()

    raw_token1 = "fake_token_alpha_12345"
    raw_token2 = "fake_token_beta_67890"

    p1 = InstagramPage.objects.create(
        name="Page 1",
        slug="page-1",
        encrypted_token=encrypt_token(raw_token1, key=fernet_key),
    )
    p2 = InstagramPage.objects.create(
        name="Page 2",
        slug="page-2",
        encrypted_token=encrypt_token(raw_token2, key=fernet_key),
    )

    # Run key rotation via environment variable (not argv)
    monkeypatch.setenv("FIELD_ENCRYPTION_KEY", fernet_key)
    monkeypatch.setenv("NEW_FIELD_ENCRYPTION_KEY", new_key)

    call_command("rotate_encryption_key")

    p1.refresh_from_db()
    p2.refresh_from_db()

    # Old key fails
    with pytest.raises(Exception):
        decrypt_token(p1.encrypted_token, key=fernet_key)

    # New key decrypts correctly
    assert decrypt_token(p1.encrypted_token, key=new_key) == raw_token1
    assert decrypt_token(p2.encrypted_token, key=new_key) == raw_token2


@pytest.mark.django_db
def test_no_tokens_in_logs_or_exceptions_across_crypto_lifecycle(caplog, settings, fernet_key, monkeypatch):
    """AC-007-04: Automated verification that plaintext tokens never leak into logs or exceptions

    across encrypt, decrypt, key rotation, corrupted ciphertext, and decryption failure paths.
    """
    import logging
    from cryptography.fernet import InvalidToken

    caplog.set_level(logging.DEBUG)

    plain_token = "mock_super_secret_token_for_leak_check_9999"
    wrong_key = Fernet.generate_key().decode()
    new_key = Fernet.generate_key().decode()

    # 1. Encrypt path
    ciphertext = encrypt_token(plain_token, key=fernet_key)
    assert plain_token not in caplog.text

    # 2. Decrypt path
    recovered = decrypt_token(ciphertext, key=fernet_key)
    assert recovered == plain_token
    assert plain_token not in caplog.text

    # 3. Key rotation path
    InstagramPage.objects.create(
        name="Crypto Log Test Page",
        slug="crypto-log-test-page",
        encrypted_token=ciphertext,
    )
    monkeypatch.setenv("FIELD_ENCRYPTION_KEY", fernet_key)
    monkeypatch.setenv("NEW_FIELD_ENCRYPTION_KEY", new_key)

    call_command("rotate_encryption_key")
    assert plain_token not in caplog.text

    # 4. Failure path: Decrypt with wrong key
    with pytest.raises(InvalidToken) as exc_info:
        decrypt_token(ciphertext, key=wrong_key)
    assert plain_token not in str(exc_info.value)
    assert plain_token not in caplog.text
    assert "Failed to decrypt token: invalid key or corrupted ciphertext." in caplog.text

    # 5. Failure path: Decrypt corrupted ciphertext
    corrupted_cipher = ciphertext[:-8] + "XXXXAAAA"
    with pytest.raises(Exception) as exc_info2:
        decrypt_token(corrupted_cipher, key=new_key)
    assert plain_token not in str(exc_info2.value)
    assert plain_token not in caplog.text

    # 6. Overall audit: plain token string never appears in captured log text
    assert plain_token not in caplog.text

