"""Timezone-aware schedule calculations and due-time execution."""

from datetime import datetime, timedelta
from datetime import timezone as datetime_timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.utils import timezone
from django.core.exceptions import ValidationError

from accounts.services import audit
from lumacrawl.models import CrawlSchedule
from lumacrawl.run_control import RunAlreadyActive, start_run


def next_occurrence(schedule: CrawlSchedule, *, after=None):
    after = after or timezone.now()
    try:
        zone = ZoneInfo(schedule.timezone)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown time zone: {schedule.timezone}") from exc
    local_after = after.astimezone(zone)
    weekdays = set(schedule.weekdays or [])
    for offset in range(0, 15):
        day = local_after.date() + timedelta(days=offset)
        if weekdays and day.isoweekday() not in weekdays:
            continue
        naive = datetime.combine(day, schedule.local_time)
        for fold in (0, 1):
            candidate = naive.replace(tzinfo=zone, fold=fold)
            roundtrip = candidate.astimezone(datetime_timezone.utc).astimezone(zone).replace(tzinfo=None)
            if roundtrip != naive or candidate <= local_after:
                continue
            return candidate.astimezone(datetime_timezone.utc)
    raise ValueError("No valid schedule occurrence found in the next 14 days.")


def schedule_due_runs(*, now=None):
    now = now or timezone.now()
    started = []
    for schedule in CrawlSchedule.objects.filter(
        enabled=True, next_run_at__isnull=False, next_run_at__lte=now
    ).select_related("profile"):
        try:
            run = start_run(actor=schedule.created_by, profile_slug=schedule.profile.slug)
        except RunAlreadyActive:
            schedule.last_result = "Skipped: another crawl was active."
            audit("crawler.schedule_skipped", actor=schedule.created_by, target=schedule,
                  metadata={"reason": "active_run"})
        except (ValidationError, OSError) as exc:
            schedule.last_result = f"Failed: {type(exc).__name__}"
            audit("crawler.schedule_failed", actor=schedule.created_by, target=schedule,
                  metadata={"reason": type(exc).__name__})
        else:
            schedule.last_run_at = now
            schedule.last_result = f"Started run {run.pk}."
            started.append(run.pk)
            audit("crawler.schedule_started", actor=schedule.created_by, target=schedule,
                  metadata={"run_id": run.pk, "profile": schedule.profile.slug})
        schedule.next_run_at = next_occurrence(schedule, after=now)
        schedule.save(update_fields=["next_run_at", "last_run_at", "last_result"])
    return started


def update_due_times(*, after=None):
    after = after or timezone.now()
    for schedule in CrawlSchedule.objects.filter(enabled=True, next_run_at__isnull=True):
        try:
            schedule.next_run_at = next_occurrence(schedule, after=after)
        except ValueError:
            continue
        schedule.save(update_fields=["next_run_at"])


def preview_occurrences(schedule: CrawlSchedule, *, count=5, after=None):
    result = []
    cursor = after or timezone.now()
    for _ in range(count):
        cursor = next_occurrence(schedule, after=cursor)
        result.append(cursor)
    return result
