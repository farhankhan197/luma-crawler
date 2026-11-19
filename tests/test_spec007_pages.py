"""Tests for Spec 007: Health, System Settings, Backups, and Notifications pages (REQ-007-05, REQ-007-07)."""

import pytest
from django.contrib.auth.models import Group, User
from django.test import Client

from accounts.models import SecurityProfile


@pytest.fixture
def admin_client(db):
    admin_group, _ = Group.objects.get_or_create(name="Admin")
    admin = User.objects.create_user(username="sysadmin", password="pw")
    admin.groups.add(admin_group)
    SecurityProfile.objects.create(user=admin, totp_confirmed=True)

    client = Client()
    client.force_login(admin)
    return client


@pytest.mark.django_db
def test_health_page_traffic_lights_and_checks(admin_client):
    """REQ-007-05: Health page shows traffic lights and plain language explanations."""
    resp = admin_client.get("/system/health/")
    assert resp.status_code == 200
    content = resp.content.decode()

    # Verify check names exist
    assert "Web Application" in content
    assert "Scheduler Heartbeat" in content
    assert "Crawler Scope" in content
    assert "Backfill Progress" in content
    assert "Database Size" in content
    assert "Last Backup" in content
    assert "Disk Space" in content
    assert "App Version" in content


@pytest.mark.django_db
def test_system_settings_masks_secrets(admin_client, settings):
    """REQ-007-07: Settings page displays configuration and masks secrets."""
    settings.ALERT_WEBHOOK_URL = "https://discord.com/api/webhooks/123456/secret_token_abc"
    settings.FIELD_ENCRYPTION_KEY = "super_secret_fernet_key_1234567890"

    resp = admin_client.get("/system/settings/")
    assert resp.status_code == 200
    content = resp.content.decode()

    assert "System Settings" in content
    assert "Retention Period" in content
    # Secrets must not appear in plaintext
    assert "secret_token_abc" not in content
    assert "super_secret_fernet_key" not in content


@pytest.mark.django_db
def test_backups_page_and_download(admin_client, tmp_path, monkeypatch):
    """REQ-007-03: Backups page lists backups and allows download."""
    backup_file = tmp_path / "luma_backup_20261118T100000Z.sqlite3"
    backup_file.write_text("sqlite format 3 mock content")

    monkeypatch.setattr("lumacrawl.backups.DEFAULT_BACKUP_DIR", str(tmp_path))

    resp = admin_client.get("/system/backups/")
    assert resp.status_code == 200
    content = resp.content.decode()
    assert "luma_backup_20261118T100000Z.sqlite3" in content

    # Test download endpoint
    dl_resp = admin_client.get(f"/system/backups/{backup_file.name}/download/")
    assert dl_resp.status_code == 200
    assert dl_resp.getvalue() == b"sqlite format 3 mock content"


@pytest.mark.django_db
def test_backup_download_requires_2fa_and_admin_permission(tmp_path, monkeypatch):
    """Item 3: Confirm backup download requires 2FA and admin permission."""
    backup_file = tmp_path / "luma_backup_security_test.sqlite3"
    backup_file.write_text("sqlite format 3 security test")
    monkeypatch.setattr("lumacrawl.backups.DEFAULT_BACKUP_DIR", str(tmp_path))

    download_url = f"/system/backups/{backup_file.name}/download/"
    client = Client()

    # 1. Anonymous user is redirected to login
    anon_resp = client.get(download_url)
    assert anon_resp.status_code == 302
    assert "/accounts/login" in anon_resp["Location"]

    # 2. Authenticated user without Admin role receives 403 Forbidden
    operator_group, _ = Group.objects.get_or_create(name="Scraper Operator")
    operator = User.objects.create_user(username="operator_user", password="pw")
    operator.groups.add(operator_group)
    SecurityProfile.objects.create(user=operator, totp_confirmed=True)

    client.force_login(operator)
    forbidden_resp = client.get(download_url)
    assert forbidden_resp.status_code == 403

    # 3. Authenticated Admin WITHOUT 2FA confirmed is redirected to 2FA setup
    admin_group, _ = Group.objects.get_or_create(name="Admin")
    admin_no_2fa = User.objects.create_user(username="admin_unconfirmed_2fa", password="pw")
    admin_no_2fa.groups.add(admin_group)
    SecurityProfile.objects.create(user=admin_no_2fa, totp_confirmed=False)

    client.force_login(admin_no_2fa)
    no_2fa_resp = client.get(download_url)
    assert no_2fa_resp.status_code == 302
    assert "/accounts/2fa/setup/" in no_2fa_resp["Location"]

    # 4. Authenticated Admin WITH 2FA confirmed successfully downloads the file
    admin_2fa = User.objects.create_user(username="admin_confirmed_2fa", password="pw")
    admin_2fa.groups.add(admin_group)
    SecurityProfile.objects.create(user=admin_2fa, totp_confirmed=True)

    client.force_login(admin_2fa)
    ok_resp = client.get(download_url)
    assert ok_resp.status_code == 200
    assert ok_resp.getvalue() == b"sqlite format 3 security test"


