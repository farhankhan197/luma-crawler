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
    raw_token = "EAABwzL12345fake_instagram_long_lived_token_secret"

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
    assert mask_secret("EAABwzL12345secret") == "EAAB...cret"
    assert mask_secret("short") == "********"
    assert mask_secret("") == ""


@pytest.mark.django_db
def test_key_rotation_command(settings, fernet_key):
    """manage.py rotate_encryption_key re-encrypts tokens from old key to new key."""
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

    # Run key rotation
    call_command("rotate_encryption_key", old_key=fernet_key, new_key=new_key)

    p1.refresh_from_db()
    p2.refresh_from_db()

    # Old key fails
    with pytest.raises(Exception):
        decrypt_token(p1.encrypted_token, key=fernet_key)

    # New key decrypts correctly
    assert decrypt_token(p1.encrypted_token, key=new_key) == raw_token1
    assert decrypt_token(p2.encrypted_token, key=new_key) == raw_token2
