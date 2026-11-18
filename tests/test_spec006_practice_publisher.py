"""Tests for Spec 006: Pre-publish check, Event drift, and Practice Publisher."""

import socket
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group, User
from django.utils import timezone

from accounts.models import InstagramPage, PageMembership
from lumacrawl.emergency_stop import activate_emergency_stop, clear_emergency_stop
from lumacrawl.models import (
    Event,
    EventHost,
    Host,
    Notification,
    Post,
    PracticePublishLog,
)
from lumacrawl.practice_publisher import publish_due_posts
from lumacrawl.pre_publish import handle_event_drift, run_pre_publish_check


@pytest.fixture
def publisher_setup(db):
    admin_group, _ = Group.objects.get_or_create(name="Admin")
    admin = User.objects.create_user(username="admin_pub", password="pw")
    admin.groups.add(admin_group)

    page = InstagramPage.objects.create(
        name="Publisher Test Page",
        slug="pub-test-page",
        account_type="practice",
        daily_cap=2,
        min_gap_minutes=180,
    )

    approver = User.objects.create_user(username="approver_pub", email="app@test.com")
    PageMembership.objects.create(user=approver, page=page, role=PageMembership.ROLE_APPROVER)

    event = Event.objects.create(
        luma_id="pub-evt-1",
        name="Original Tech Conference",
        start_at=timezone.now() + timedelta(days=2),
        venue_name="Main Auditorium",
        visibility="public",
        city="Bengaluru, India",
    )

    return {
        "admin": admin,
        "page": page,
        "approver": approver,
        "event": event,
    }


@pytest.mark.django_db
def test_pre_publish_check_drift_detection(publisher_setup):
    """AC-006-04: Given an approved post whose event title changes, pre-publish check fails."""
    page = publisher_setup["page"]
    event = publisher_setup["event"]

    post = Post.objects.create(
        page=page,
        event=event,
        state=Post.STATE_APPROVED,
        caption="Sample caption",
        image_url="https://example.com/image.jpg",
        event_snapshot={
            "name": "Original Tech Conference",
            "start_at": event.start_at.isoformat(),
            "venue_name": "Main Auditorium",
            "visibility": "public",
        },
    )

    # 1. Clean check passes
    ok, reason = run_pre_publish_check(post)
    assert ok is True
    assert reason == ""

    # 2. Event title drift
    event.name = "Drifted Title Conference"
    event.save()
    ok, reason = run_pre_publish_check(post)
    assert ok is False
    assert "title changed" in reason.lower()

    # 3. Host opt-out
    event.name = "Original Tech Conference"
    event.save()
    host = Host.objects.create(luma_id="host-1", name="Keynote Speaker", opted_out=True)
    EventHost.objects.create(event=event, host=host, role=EventHost.ROLE_HOST)
    ok, reason = run_pre_publish_check(post)
    assert ok is False
    assert "opted out" in reason.lower()


@pytest.mark.django_db
def test_handle_event_drift_holds_posts_and_notifies(publisher_setup):
    """REQ-006-10: Crawl drift moves unpublished posts to Held and notifies approvers."""
    page = publisher_setup["page"]
    event = publisher_setup["event"]
    approver = publisher_setup["approver"]

    post = Post.objects.create(
        page=page,
        event=event,
        state=Post.STATE_SCHEDULED,
        caption="Sample caption",
        image_url="https://example.com/image.jpg",
        event_snapshot={
            "name": "Original Tech Conference",
            "start_at": event.start_at.isoformat(),
            "venue_name": "Main Auditorium",
        },
    )

    # Change venue
    event.venue_name = "New Hall B"
    event.save()

    held = handle_event_drift(event)
    assert len(held) == 1
    post.refresh_from_db()
    assert post.state == Post.STATE_HELD
    assert "venue changed" in post.held_reason

    # Notification sent
    notif = Notification.objects.filter(recipient=approver, kind=Notification.KIND_HELD).first()
    assert notif is not None
    assert "drift" in notif.body.lower()


@pytest.mark.django_db
def test_practice_publisher_network_isolation_and_idempotence(publisher_setup, monkeypatch):
    """AC-006-05, AC-006-06: Zero network calls, logs payloads, idempotent."""
    page = publisher_setup["page"]
    event = publisher_setup["event"]

    # Block socket connection attempts to prove zero network calls
    def block_connect(*args, **kwargs):
        raise RuntimeError("Network call attempted during practice publishing!")

    monkeypatch.setattr(socket.socket, "connect", block_connect)

    now = timezone.now()
    post = Post.objects.create(
        page=page,
        event=event,
        state=Post.STATE_SCHEDULED,
        caption="Practice publish caption",
        image_url="https://example.com/test.jpg",
        scheduled_for=now - timedelta(minutes=5),
        event_snapshot={
            "name": event.name,
            "start_at": event.start_at.isoformat(),
            "venue_name": event.venue_name,
        },
    )

    # Run publisher 1st time
    published = publish_due_posts(now=now)
    assert len(published) == 1
    post.refresh_from_db()
    assert post.state == Post.STATE_PRACTICE_PUBLISHED

    log = PracticePublishLog.objects.filter(post=post).first()
    assert log is not None
    assert log.payload["is_practice"] is True
    assert log.payload["caption"] == "Practice publish caption"

    # Run publisher 2nd and 3rd time (idempotence test)
    published2 = publish_due_posts(now=now)
    assert len(published2) == 0

    published3 = publish_due_posts(now=now)
    assert len(published3) == 0

    # Assert exactly one log exists
    assert PracticePublishLog.objects.filter(post=post).count() == 1


@pytest.mark.django_db
def test_emergency_stop_publishing_behavior(publisher_setup):
    """AC-006-08: Emergency stop halts publishing; clearing moves past-due posts to held."""
    admin = publisher_setup["admin"]
    page = publisher_setup["page"]
    event = publisher_setup["event"]

    now = timezone.now()
    post = Post.objects.create(
        page=page,
        event=event,
        state=Post.STATE_SCHEDULED,
        caption="Emergency stop test",
        image_url="https://example.com/test.jpg",
        scheduled_for=now - timedelta(minutes=10),
        event_snapshot={
            "name": event.name,
            "start_at": event.start_at.isoformat(),
            "venue_name": event.venue_name,
        },
    )

    # Activate global emergency stop
    stop = activate_emergency_stop("global", actor=admin, reason="Test emergency halt")

    # Try publishing: must skip
    published = publish_due_posts(now=now)
    assert len(published) == 0
    post.refresh_from_db()
    assert post.state == Post.STATE_SCHEDULED

    # Clear emergency stop: past-due post moves to Held, NEVER published!
    clear_emergency_stop(stop, actor=admin)
    post.refresh_from_db()
    assert post.state == Post.STATE_HELD
    assert "passed during emergency stop" in post.held_reason
