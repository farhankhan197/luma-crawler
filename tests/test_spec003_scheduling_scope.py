from datetime import time
from datetime import timezone as dt_timezone

import pytest
from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.utils import timezone

from lumacrawl.models import CrawlSchedule, CrawlScope, RunProfile
from lumacrawl.scheduling import next_occurrence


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
def test_rate_setting_clamps_requested_value_to_server_ceiling(client, settings):
    admin = User.objects.create_user(username="rate-admin", password="secret")
    admin.groups.add(Group.objects.create(name="Admin"))
    client.force_login(admin)
    settings.CRAWL_MAX_REQUESTS_PER_SECOND = 0.5
    response = client.post("/scraper/rate/", {"requests_per_second": "99"})
    assert response.status_code == 200
    assert cache.get("crawler:requests_per_second") == 0.5


@pytest.mark.django_db
def test_scraper_operator_can_manage_scope_but_not_rate(client):
    operator = User.objects.create_user(username="scope-operator", password="secret")
    operator.groups.add(Group.objects.create(name="Scraper Operator"))
    client.force_login(operator)
    assert client.get("/scraper/scope/").status_code == 200
    assert client.get("/scraper/rate/").status_code == 403

