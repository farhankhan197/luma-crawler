"""Data retention service for Spec 007: trims raw_json on past events (REQ-007-09)."""

import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from lumacrawl.models import Event

logger = logging.getLogger(__name__)


def trim_past_event_json(retention_days: int = None, now=None, include_backfilled: bool = False) -> int:
    """Clear raw_json on events past their retention period, preserving backfilled events by default."""
    if retention_days is None:
        retention_days = int(getattr(settings, "EVENT_RAW_JSON_RETENTION_DAYS", 180))

    if now is None:
        now = timezone.now()

    cutoff_date = now - timedelta(days=retention_days)

    # Find events whose start_at is before cutoff and raw_json is not already empty.
    # Backfilled events (is_backfilled=True) are exempt by default to retain full payload fidelity (REQ-007A-08).
    query = Event.objects.filter(start_at__lt=cutoff_date).exclude(raw_json={})
    if not include_backfilled:
        query = query.filter(is_backfilled=False)

    count = 0
    # Batch update for efficiency
    for event in query.iterator(chunk_size=1000):
        event.raw_json = {}
        event.save(update_fields=["raw_json"])
        count += 1

    logger.info("Trimmed raw_json on %d past events older than %d days.", count, retention_days)
    return count
