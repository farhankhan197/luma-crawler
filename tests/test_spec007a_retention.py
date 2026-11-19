"""Tests for Spec 007A: Retention exemption for backfilled events (REQ-007A-08, AC-007A-06)."""

from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from lumacrawl.models import Event
from lumacrawl.retention import trim_past_event_json


@pytest.mark.django_db
def test_retention_exempts_backfilled_events():
    """AC-007A-06: Backfilled events older than retention cutoff preserve raw_json while regular events are trimmed."""
    now = timezone.now()
    past_date = now - timedelta(days=200)

    # 1. Regular live event older than 180 days
    live_event = Event.objects.create(
        luma_id="evt-live-old-1",
        name="Old Live Event",
        start_at=past_date,
        is_backfilled=False,
        raw_json={"event_payload": "live_data_to_prune"},
    )

    # 2. Backfilled historical event older than 180 days
    backfill_event = Event.objects.create(
        luma_id="evt-backfill-old-2",
        name="Historical Backfill Event",
        start_at=past_date,
        is_backfilled=True,
        raw_json={"historical_fidelity": "must_preserve_for_research"},
    )

    # 3. Recent event (within retention cutoff)
    recent_event = Event.objects.create(
        luma_id="evt-recent-3",
        name="Recent Event",
        start_at=now - timedelta(days=30),
        is_backfilled=False,
        raw_json={"recent_data": "active"},
    )

    # Execute trim_past_event_json with 180-day retention
    trimmed_count = trim_past_event_json(retention_days=180, now=now)
    assert trimmed_count == 1

    live_event.refresh_from_db()
    backfill_event.refresh_from_db()
    recent_event.refresh_from_db()

    # Live old event has raw_json wiped to empty dict
    assert live_event.raw_json == {}

    # Backfilled historical event preserved its raw_json intact!
    assert backfill_event.raw_json == {"historical_fidelity": "must_preserve_for_research"}

    # Recent event preserved its raw_json intact
    assert recent_event.raw_json == {"recent_data": "active"}

    # Test explicit override via CLI flag --include-backfilled
    call_command("trim_past_event_json", days=180, include_backfilled=True)
    backfill_event.refresh_from_db()
    assert backfill_event.raw_json == {}
