"""Shared cross-process request start limiter for the configured ceiling."""

from django.conf import settings
from django.db import transaction
from django.utils import timezone


def reserve_slot(next_allowed_at, now, interval_seconds):
    slot = max(now, next_allowed_at)
    return slot, slot + timezone.timedelta(seconds=interval_seconds)


def is_off_peak(now=None) -> bool:
    """Off-peak is defined as 00:00 to 06:00 UTC, or when pending live queue has 0 items."""
    if now is None:
        now = timezone.now()
    if 0 <= now.hour < 6:
        return True
    from lumacrawl.models import CrawlTarget
    has_live = CrawlTarget.objects.filter(
        status=CrawlTarget.STATUS_PENDING,
    ).exclude(
        kind__in=(CrawlTarget.KIND_CALENDAR_HISTORY, CrawlTarget.KIND_PROFILE_HISTORY),
    ).exists()
    return not has_live


def get_backfill_rps_ceiling(now=None) -> float:
    """Returns 0.5 RPS during off-peak and 0.2 RPS during peak."""
    return 0.5 if is_off_peak(now) else 0.2


def wait_for_request_slot(is_backfill: bool = False):
    from lumacrawl.models import RequestRateState
    from django.core.cache import cache

    # 1. Backfill-specific rate check (0.5 RPS off-peak, 0.2 RPS peak)
    if is_backfill:
        bf_ceiling = get_backfill_rps_ceiling()
        bf_interval = 1 / bf_ceiling
        with transaction.atomic():
            bf_state, _ = RequestRateState.objects.select_for_update().get_or_create(key="backfill")
            now = timezone.now()
            bf_slot, bf_state.next_allowed_at = reserve_slot(bf_state.next_allowed_at, now, bf_interval)
            bf_state.save(update_fields=["next_allowed_at"])
        bf_delay = max(0.0, (bf_slot - timezone.now()).total_seconds())
        if bf_delay:
            import time
            time.sleep(bf_delay)

    # 2. Global hard limiter (default: 1.0 RPS across all crawlers)
    # Strictly overrides and governs total outbound network throughput
    ceiling = max(float(cache.get("crawler:requests_per_second", settings.CRAWL_MAX_REQUESTS_PER_SECOND)), 0.01)
    interval = 1 / ceiling
    with transaction.atomic():
        state, _ = RequestRateState.objects.select_for_update().get_or_create(key="global")
        now = timezone.now()
        slot, state.next_allowed_at = reserve_slot(state.next_allowed_at, now, interval)
        state.save(update_fields=["next_allowed_at"])
    delay = max(0.0, (slot - timezone.now()).total_seconds())
    if delay:
        import time
        time.sleep(delay)
