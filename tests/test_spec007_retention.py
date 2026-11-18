"""Tests for Spec 007: Retention trimming and host purging (REQ-007-09, AC-007-06)."""

from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from lumacrawl.models import Event, EventHost, EventSnapshot, Host
from lumacrawl.retention import trim_past_event_json


@pytest.mark.django_db
def test_retention_trims_raw_json_on_past_events():
    """AC-007-06: Events older than retention period have raw_json cleared; typed columns remain."""
    now = timezone.now()
    old_date = now - timedelta(days=200)
    recent_date = now - timedelta(days=30)

    # 1. Event older than 180 days
    old_event = Event.objects.create(
        luma_id="retention-old-1",
        name="Ancient Meetup 2025",
        start_at=old_date,
        city="Bengaluru, India",
        raw_json={"large_payload": "full_html_data_blob_12345"},
    )
    # Add snapshot
    EventSnapshot.objects.create(event=old_event, content_hash="hash123")

    # 2. Event younger than 180 days
    recent_event = Event.objects.create(
        luma_id="retention-recent-1",
        name="Recent Workshop",
        start_at=recent_date,
        city="Mumbai, India",
        raw_json={"keep_payload": "active_data"},
    )

    trimmed = trim_past_event_json(retention_days=180, now=now)
    assert trimmed == 1

    old_event.refresh_from_db()
    assert old_event.raw_json == {}
    assert old_event.name == "Ancient Meetup 2025"  # Typed column remains
    assert old_event.city == "Bengaluru, India"
    assert old_event.snapshots.count() == 1  # Snapshot remains

    recent_event.refresh_from_db()
    assert recent_event.raw_json == {"keep_payload": "active_data"}  # Preserved


@pytest.mark.django_db
def test_purge_host_removes_host_and_events():
    """AC-007-06: purge_host removes a host and their events on request."""
    host = Host.objects.create(
        luma_id="purge-host-1",
        slug="purge-speaker",
        name="Purged Speaker",
    )
    event1 = Event.objects.create(
        luma_id="purge-evt-1",
        name="Purgeable Event 1",
    )
    event2 = Event.objects.create(
        luma_id="purge-evt-2",
        name="Purgeable Event 2",
    )
    EventHost.objects.create(host=host, event=event1, role=EventHost.ROLE_CREATOR)
    EventHost.objects.create(host=host, event=event2, role=EventHost.ROLE_HOST)

    assert Event.objects.filter(luma_id__in=["purge-evt-1", "purge-evt-2"]).count() == 2

    # Run purge command
    call_command("purge_host", "purge-speaker")

    # Events deleted
    assert Event.objects.filter(luma_id__in=["purge-evt-1", "purge-evt-2"]).count() == 0

    # Host profile cleared and marked opted out
    host.refresh_from_db()
    assert host.name == ""
    assert host.opted_out is True
