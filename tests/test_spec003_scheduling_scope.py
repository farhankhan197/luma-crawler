from datetime import time, timedelta
from datetime import timezone as dt_timezone

import pytest
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.utils import timezone

from accounts.models import SecurityProfile
from lumacrawl.models import CrawlRun, CrawlSchedule, CrawlScope, RunProfile
from lumacrawl.scheduling import next_occurrence, preview_occurrences, schedule_due_runs


@pytest.mark.django_db
def test_default_scope_is_india_only_without_city_or_category_restrictions():
    scope = CrawlScope.current()
    assert scope is None or scope.countries == ["IN"]
    assert scope is None or scope.cities == []
    assert scope is None or scope.categories == []


@pytest.mark.django_db
def test_schedule_weekday_and_timezone_are_applied():
    profile = RunProfile.objects.create(slug="schedule-test", name="Schedule test")
    schedule = CrawlSchedule.objects.create(
        name="Tuesday morning", profile=profile, timezone="Asia/Kolkata",
        weekdays=[2], local_time=time(2, 0),
    )
    after = timezone.datetime(2026, 11, 17, 1, 0, tzinfo=dt_timezone.utc)
    occurrence = next_occurrence(schedule, after=after)
    from zoneinfo import ZoneInfo
    assert occurrence.astimezone(ZoneInfo("Asia/Kolkata")).isoweekday() == 2
    assert occurrence.astimezone(ZoneInfo("Asia/Kolkata")).hour == 2


@pytest.mark.django_db
def test_schedule_rejects_unknown_timezone():
    profile = RunProfile.objects.create(slug="bad-zone", name="Bad zone")
    schedule = CrawlSchedule.objects.create(
        name="Bad zone", profile=profile, timezone="Nowhere/There",
        local_time=time(2, 0),
    )
    with pytest.raises(ValueError, match="Unknown time zone"):
        next_occurrence(schedule)


@pytest.mark.django_db
def test_due_schedule_starts_one_run_and_sets_next_five_preview_times(client):
    from unittest.mock import Mock, patch

    user = User.objects.create_user(username="schedule-admin", email="a@example.test")
    user.groups.add(Group.objects.get_or_create(name="Admin")[0])
    SecurityProfile.objects.create(user=user, totp_confirmed=True)
    profile = RunProfile.objects.get(slug="quick_refresh")
    now = timezone.now()
    schedule = CrawlSchedule.objects.create(
        name="Due schedule", profile=profile, timezone="Asia/Kolkata",
        weekdays=[], local_time=time(2, 0), next_run_at=now - timedelta(seconds=1),
        created_by=user,
    )
    with patch("lumacrawl.run_control.subprocess.Popen", return_value=Mock(pid=4001)) as popen:
        started = schedule_due_runs(now=now)
    assert len(started) == 1
    assert CrawlRun.objects.filter(active_slot=1).count() == 1
    assert popen.call_count == 1
    schedule.refresh_from_db()
    future = preview_occurrences(schedule, count=5, after=now)
    assert len(future) == 5
    assert future == sorted(future)
    assert future[0] > now
    client.force_login(user)
    page = client.get("/scraper/schedules/")
    assert page.status_code == 200
    assert page.content.count(b"<li>") == 5


@pytest.mark.django_db
def test_due_schedule_logs_skip_when_another_run_is_active():
    from accounts.models import AuditLog

    user = User.objects.create_user(username="schedule-operator")
    user.groups.add(Group.objects.get_or_create(name="Scraper Operator")[0])
    profile = RunProfile.objects.get(slug="quick_refresh")
    now = timezone.now()
    CrawlRun.objects.create(status=CrawlRun.STATUS_RUNNING, active_slot=1)
    schedule = CrawlSchedule.objects.create(
        name="Skipped schedule", profile=profile, timezone="Asia/Kolkata",
        weekdays=[], local_time=time(2, 0), next_run_at=now - timedelta(seconds=1),
        created_by=user,
    )
    assert schedule_due_runs(now=now) == []
    schedule.refresh_from_db()
    assert schedule.last_result.startswith("Skipped:")
    assert AuditLog.objects.filter(action="crawler.schedule_skipped", target_id=str(schedule.pk)).exists()


@pytest.mark.django_db
def test_rate_setting_clamps_requested_value_to_server_ceiling(client, settings):
    admin = User.objects.create_user(username="rate-admin", password="secret")
    admin.groups.add(Group.objects.get_or_create(name="Admin")[0])
    SecurityProfile.objects.create(user=admin, totp_confirmed=True)
    client.force_login(admin)
    settings.CRAWL_MAX_REQUESTS_PER_SECOND = 0.5
    response = client.post("/scraper/rate/", {"requests_per_second": "99"})
    assert response.status_code == 200
    assert cache.get("crawler:requests_per_second") == 0.5


@pytest.mark.django_db
def test_scraper_operator_can_manage_scope_but_not_rate(client):
    operator = User.objects.create_user(username="scope-operator", password="secret")
    operator.groups.add(Group.objects.get_or_create(name="Scraper Operator")[0])
    client.force_login(operator)
    assert client.get("/scraper/scope/").status_code == 200
    assert client.get("/scraper/rate/").status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize("proxy_enabled", [False, True])
def test_every_request_uses_shared_limiter_with_proxy_mode(proxy_enabled, settings):
    from unittest.mock import Mock, patch

    from crawler.middlewares import GlobalRateLimitMiddleware, ProxyMiddleware

    settings.USE_PROXIES = proxy_enabled
    limiter = GlobalRateLimitMiddleware()
    proxy_middleware = ProxyMiddleware(use_proxies=proxy_enabled)
    request = Mock(meta={})
    with patch("crawler.throttle.wait_for_request_slot") as wait:
        limiter.process_request(request, Mock())
        proxy_middleware.process_request(request, Mock())
    wait.assert_called_once_with()


def test_reserved_request_times_never_exceed_server_rate_ceiling():
    from datetime import datetime
    from datetime import timezone as dt_timezone
    from types import SimpleNamespace

    from crawler.throttle import reserve_slot

    now = datetime(2026, 11, 17, tzinfo=dt_timezone.utc)
    interval = 1 / 0.5
    state = SimpleNamespace(next_allowed_at=now)
    starts = []
    for _ in range(20):
        slot, state.next_allowed_at = reserve_slot(state.next_allowed_at, now, interval)
        starts.append(slot)
    assert all((right - left).total_seconds() >= interval for left, right in zip(starts, starts[1:]))

