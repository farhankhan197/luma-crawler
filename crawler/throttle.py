"""Shared cross-process request start limiter for the configured ceiling."""

from django.conf import settings
from django.db import transaction
from django.utils import timezone


def wait_for_request_slot():
    from lumacrawl.models import RequestRateState
    from django.core.cache import cache

    ceiling = max(float(cache.get("crawler:requests_per_second", settings.CRAWL_MAX_REQUESTS_PER_SECOND)), 0.01)
    interval = 1 / ceiling
    with transaction.atomic():
        state, _ = RequestRateState.objects.select_for_update().get_or_create(key="global")
        now = timezone.now()
        slot = max(now, state.next_allowed_at)
        state.next_allowed_at = slot + timezone.timedelta(seconds=interval)
        state.save(update_fields=["next_allowed_at"])
    delay = max(0.0, (slot - timezone.now()).total_seconds())
    if delay:
        import time
        time.sleep(delay)
