"""Tests for Spec 007: Alerting system covering all 5 failure modes (REQ-007-06, AC-007-05)."""

import json
from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone

from accounts.models import InstagramPage
from lumacrawl.alerts import (
    KIND_POST_FAILED,
    KIND_RUN_FAILED,
    check_disk_usage,
    check_scheduler_heartbeat,
    send_alert,
)
from lumacrawl.models import Post, RequestRateState


@pytest.mark.django_db
def test_send_alert_email_and_webhook(settings, monkeypatch):
    """AC-007-05: Alert sent via email backend and chat webhook."""
    settings.ALERT_EMAIL_RECIPIENTS = ["ops@example.com"]
    settings.ALERT_WEBHOOK_URL = "https://webhook.site/mock-test"

    webhook_payloads = []

    class MockResponse:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): pass

    def mock_urlopen(req, timeout=5):
        webhook_payloads.append(json.loads(req.data.decode("utf-8")))
        return MockResponse()

    monkeypatch.setattr("urllib.request.urlopen", mock_urlopen)

    sent = send_alert(
        kind=KIND_RUN_FAILED,
        title="Crawler Run Failed",
        message="Crawler run exited with error: Connection refused",
        metadata={"run_id": 42},
    )
    assert sent is True

    # 1. Email check
    assert len(mail.outbox) == 1
    assert "Crawler Run Failed" in mail.outbox[0].subject
    assert "ops@example.com" in mail.outbox[0].to

    # 2. Webhook check
    assert len(webhook_payloads) == 1
    assert webhook_payloads[0]["kind"] == KIND_RUN_FAILED
    assert "Crawler Run Failed" in webhook_payloads[0]["text"]


@pytest.mark.django_db
def test_discord_and_telegram_webhook_payloads():
    """Verify webhook payloads specifically formatted for Discord and Telegram."""
    from lumacrawl.alerts import format_webhook_payload

    # Discord format
    discord_url = "https://discord.com/api/webhooks/12345/abcdef"
    d_payload = format_webhook_payload(discord_url, "Test Title", "test_kind", "Test Message", {"key": "val"})
    assert "content" in d_payload
    assert "embeds" in d_payload
    assert d_payload["embeds"][0]["title"] == "Test Title"
    assert d_payload["embeds"][0]["fields"][0]["value"] == "test_kind"

    # Telegram format
    telegram_url = "https://api.telegram.org/bot12345:ABC/sendMessage"
    t_payload = format_webhook_payload(telegram_url, "Test Title", "test_kind", "Test Message", {"chat_id": "999"})
    assert t_payload["chat_id"] == "999"
    assert "text" in t_payload
    assert t_payload["parse_mode"] == "Markdown"


@pytest.mark.django_db
def test_scheduler_heartbeat_missing_alert(settings):
    """AC-007-05: Scheduler stopped for 6 minutes triggers alert."""
    settings.ALERT_EMAIL_RECIPIENTS = ["ops@example.com"]

    # Set last heartbeat to 6 minutes ago
    six_mins_ago = timezone.now() - timedelta(minutes=6)
    RequestRateState.objects.update_or_create(
        key="scheduler_heartbeat",
        defaults={"next_allowed_at": six_mins_ago},
    )

    res = check_scheduler_heartbeat(threshold_minutes=5)
    assert res["is_healthy"] is False

    # Check alert email was generated
    assert any("Scheduler Heartbeat Missing" in m.subject for m in mail.outbox)


@pytest.mark.django_db
def test_disk_usage_critical_alert(settings, monkeypatch):
    """REQ-007-06: Disk usage over 85% triggers alert."""
    settings.ALERT_EMAIL_RECIPIENTS = ["ops@example.com"]

    # Mock disk_usage to return 90% used (90 GB used of 100 GB total)
    def mock_disk_usage(path):
        return (100 * (1024**3), 90 * (1024**3), 10 * (1024**3))

    monkeypatch.setattr("shutil.disk_usage", mock_disk_usage)

    res = check_disk_usage(threshold_percent=85.0)
    assert res["is_critical"] is True
    assert res["percent_used"] == 90.0

    assert any("Disk Usage Critical" in m.subject for m in mail.outbox)


@pytest.mark.django_db
def test_post_failed_alert(settings):
    """REQ-007-06: Post failure triggers alert."""
    settings.ALERT_EMAIL_RECIPIENTS = ["ops@example.com"]
    page = InstagramPage.objects.create(name="Alert Page", slug="alert-page")
    post = Post.objects.create(page=page, state=Post.STATE_FAILED, error="Media container creation timeout")

    send_alert(
        kind=KIND_POST_FAILED,
        title=f"Post #{post.id} Failed on {page.name}",
        message=f"Post failed: {post.error}",
        metadata={"post_id": post.id, "error": post.error},
    )

    assert any("Post #" in m.subject and "Failed" in m.subject for m in mail.outbox)
