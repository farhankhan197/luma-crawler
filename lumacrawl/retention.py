"""Data retention service for Spec 007: trims raw_json on past events (REQ-007-09)."""

import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from lumacrawl.models import Event

logger = logging.getLogger(__name__)


def trim_past_event_json(retention_days: int = None, now=None) -> int:
    """Clear raw_json on events past their retention period, preserving typed columns and snapshots."""
    if retention_days is None:
        retention_days = int(getattr(settings, "EVENT_RAW_JSON_RETENTION_DAYS", 180))

    if now is None:
        now = timezone.now()

    cutoff_date = now - timedelta(days=retention_days)

    # Find events whose start_at is before cutoff and raw_json is not already empty
    stale_events = Event.objects.filter(
        start_at__lt=cutoff_date,
    ).exclude(raw_json={})

    count = 0
    # Batch update for efficiency
    for event in stale_events.iterator(chunk_size=1000):
        event.raw_json = {}
        event.save(update_fields=["raw_json"])
        count += 1

    logger.info("Trimmed raw_json on %d past events older than %d days.", count, retention_days)
    return count
