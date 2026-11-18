"""Tests for Spec 006: Expiry job, notifications digest, and legacy import."""

from datetime import timedelta
from io import StringIO

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.utils import timezone

from accounts.models import InstagramPage, PageMembership
from lumacrawl.expiry import expire_stale_posts
from lumacrawl.models import Event, InstagramPost, Notification, Post
from lumacrawl.notifications import notify_held_or_failed_post, send_daily_digest


@pytest.fixture
def expiry_setup(db):
    page = InstagramPage.objects.create(
        name="Tech India",
        slug="tech-india",
        account_type="practice",
        daily_cap=2,
    )

    approver = User.objects.create_user(username="approver_exp", email="approver@test.com")
    PageMembership.objects.create(user=approver, page=page, role=PageMembership.ROLE_APPROVER)

    past_event = Event.objects.create(
        luma_id="past-evt-1",
        name="Past Hackathon",
        start_at=timezone.now() - timedelta(hours=2),
        city="Bengaluru, India",
    )

    future_event = Event.objects.create(
        luma_id="future-evt-1",
        name="Future AI Meetup",
        start_at=timezone.now() + timedelta(days=3),
        city="Bengaluru, India",
    )

    return {
        "page": page,
        "approver": approver,
        "past_event": past_event,
        "future_event": future_event,
    }


@pytest.mark.django_db
def test_expiry_job_moves_draft_to_expired(expiry_setup):
    """AC-006-11: Given a Draft whose event started an hour ago, expiry job sets state to Expired."""
    page = expiry_setup["page"]
    past_event = expiry_setup["past_event"]
    future_event = expiry_setup["future_event"]

    stale_draft = Post.objects.create(page=page, event=past_event, state=Post.STATE_DRAFT)
    future_draft = Post.objects.create(page=page, event=future_event, state=Post.STATE_DRAFT)

    expired = expire_stale_posts()
    assert stale_draft in expired

    stale_draft.refresh_from_db()
    assert stale_draft.state == Post.STATE_EXPIRED

    future_draft.refresh_from_db()
    assert future_draft.state == Post.STATE_DRAFT


@pytest.mark.django_db
def test_daily_digest_and_immediate_notifications(expiry_setup):
    """REQ-006-14: Daily digest to approvers only; immediate alerts for held/failed."""
    page = expiry_setup["page"]
    approver = expiry_setup["approver"]
    future_event = expiry_setup["future_event"]

    # 1. Daily digest
    Post.objects.create(page=page, event=future_event, state=Post.STATE_IN_REVIEW)
    notified_count = send_daily_digest()
    assert notified_count >= 1

    digest_notif = Notification.objects.filter(recipient=approver, kind=Notification.KIND_DIGEST).first()
    assert digest_notif is not None
    assert "Daily Review Digest" in digest_notif.body

    # 2. Immediate Held notification (use separate event to respect unique constraint)
    held_event = Event.objects.create(
        luma_id="held-evt-1",
        name="Drifted Event",
        start_at=timezone.now() + timedelta(days=5),
        city="Mumbai, India",
    )
    post = Post.objects.create(page=page, event=held_event, state=Post.STATE_HELD)
    notify_held_or_failed_post(post, kind=Notification.KIND_HELD, reason="Drift in venue")
    held_notif = Notification.objects.filter(recipient=approver, kind=Notification.KIND_HELD).first()
    assert held_notif is not None
    assert "Drift in venue" in held_notif.body


@pytest.mark.django_db
def test_legacy_posts_import(expiry_setup):
    """AC-006-10 & REQ-006-16: Legacy posts imported into Post with legacy=True, none approved."""
    past_event = expiry_setup["past_event"]
    future_event = expiry_setup["future_event"]

    # Create mock legacy posts
    InstagramPost.objects.create(
        event=past_event,
        caption="Past event caption",
        status="posted",
        scheduled_at=timezone.now(),
    )
    InstagramPost.objects.create(
        event=future_event,
        caption="Future event tech caption",
        status="posted",
        scheduled_at=timezone.now(),
    )

    out = StringIO()
    call_command("import_legacy_posts", stdout=out)
    output = out.getvalue()

    assert "=== Legacy Post Import Plan ===" in output
    assert "Import complete!" in output

    # Check imported Post rows
    p1 = Post.objects.filter(event=past_event, legacy=True).first()
    assert p1 is not None
    assert p1.state == Post.STATE_EXPIRED
    assert p1.caption == "Past event caption"
    assert p1.approved_by is None
    assert p1.approved_at is None

    p2 = Post.objects.filter(event=future_event, legacy=True).first()
    assert p2 is not None
    assert p2.state == Post.STATE_DRAFT
    assert p2.caption == "Future event tech caption"
    assert p2.approved_by is None
