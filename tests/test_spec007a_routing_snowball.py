"""Tests for Spec 007A: Routing, snowball discovery, pagination, anti-starvation, and cursor resets (REQ-007A-01..REQ-007A-06)."""

import pytest
from unittest.mock import MagicMock
from django.core.management import call_command
from django.utils import timezone
from scrapy.spidermiddlewares.httperror import HttpError
from twisted.python.failure import Failure

from crawler.items import FrontierItem, EventItem
from crawler.middlewares import BlockDetectorMiddleware
from crawler.pipelines import FrontierPipeline
from crawler.spiders.luma import LumaSpider
from crawler.throttle import is_off_peak, get_backfill_rps_ceiling
from crawler.urls import host_sweep_api_url
from lumacrawl.models import CrawlControl, CrawlRun, CrawlTarget, Host


@pytest.mark.django_db
def test_enqueue_backfill_command():
    """REQ-007A-01: enqueue_backfill seeds history targets for incomplete hosts."""
    h1 = Host.objects.create(luma_id="usr-backfill-1", kind=Host.KIND_USER, slug="user1", past_events_complete=False)
    h2 = Host.objects.create(luma_id="cal-backfill-2", kind=Host.KIND_CALENDAR, slug="cal2", past_events_complete=False)
    h3 = Host.objects.create(luma_id="usr-complete-3", kind=Host.KIND_USER, slug="user3", past_events_complete=True)

    # Dry run does not write to DB
    call_command("enqueue_backfill", limit=10)
    assert not CrawlTarget.objects.filter(kind__in=(CrawlTarget.KIND_CALENDAR_HISTORY, CrawlTarget.KIND_PROFILE_HISTORY)).exists()

    # Apply creates targets with priority -10
    call_command("enqueue_backfill", "--apply", limit=10)
    t1 = CrawlTarget.objects.get(luma_id="usr-backfill-1", kind=CrawlTarget.KIND_PROFILE_HISTORY)
    t2 = CrawlTarget.objects.get(luma_id="cal-backfill-2", kind=CrawlTarget.KIND_CALENDAR_HISTORY)
    assert t1.priority == -10
    assert t2.priority == -10
    assert not CrawlTarget.objects.filter(luma_id="usr-complete-3").exists()


@pytest.mark.django_db
def test_frontier_pipeline_matches_tombstones_by_luma_id():
    """Implementation Note: FrontierPipeline drops target enqueueing for tombstoned hosts."""
    tombstoned = Host.objects.create(
        luma_id="usr-tombstone-999",
        kind=Host.KIND_USER,
        excluded=True,
        opted_out=True,
    )

    pipeline = FrontierPipeline()
    item = FrontierItem(
        url="https://api.luma.com/user/profile/events-hosting?user_api_id=usr-tombstone-999&period=past",
        kind=CrawlTarget.KIND_PROFILE_HISTORY,
        luma_id="usr-tombstone-999",
        priority=-10,
        depth=1,
    )
    pipeline.process_item(item, None)

    assert not CrawlTarget.objects.filter(luma_id="usr-tombstone-999").exists()


@pytest.mark.django_db
def test_frontier_pipeline_persists_cursor_and_cursor_resets():
    """CrawlTarget.cursor and cursor_resets are persisted by FrontierPipeline."""
    pipeline = FrontierPipeline()
    item = FrontierItem(
        url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-test&period=past",
        kind=CrawlTarget.KIND_CALENDAR_HISTORY,
        luma_id="cal-test",
        priority=-10,
        depth=1,
        cursor="cursor_token_abc_123",
        cursor_resets=1,
    )
    pipeline.process_item(item, None)

    target = CrawlTarget.objects.get(luma_id="cal-test")
    assert target.cursor == "cursor_token_abc_123"
    assert target.cursor_resets == 1


@pytest.mark.django_db
def test_spider_batch_claim_guarantees_backfill_share():
    """REQ-007A-03 / AC-007A-04: Batch claim reserves at least 20% for backfill targets."""
    # Seed 50 live targets and 20 backfill targets
    for i in range(50):
        CrawlTarget.objects.create(
            url=f"https://luma.com/live-event-{i}",
            kind=CrawlTarget.KIND_EVENT,
            country="IN",
            priority=50,
            status=CrawlTarget.STATUS_PENDING,
        )
    for i in range(20):
        CrawlTarget.objects.create(
            url=f"https://api.luma.com/calendar/get-items?calendar_api_id=cal-bf-{i}&period=past",
            kind=CrawlTarget.KIND_CALENDAR_HISTORY,
            luma_id=f"cal-bf-{i}",
            priority=-10,
            status=CrawlTarget.STATUS_PENDING,
        )

    spider = LumaSpider()
    requests = list(spider._claim_and_yield_batch())
    assert len(requests) == 50

    backfill_reqs = [r for r in requests if r.meta.get("is_backfilled")]
    live_reqs = [r for r in requests if not r.meta.get("is_backfilled")]

    # 20% of 50 = 10 minimum backfill requests
    assert len(backfill_reqs) >= 10
    assert len(live_reqs) <= 40


@pytest.mark.django_db
def test_spider_heartbeat_isolation():
    """REQ-007A-03: Spider updates CrawlRun.heartbeat_at only, never scheduler_heartbeat_at."""
    control = CrawlControl.objects.create(
        pk=1,
        state=CrawlControl.STATE_RUNNING,
        scheduler_heartbeat_at=timezone.now() - timezone.timedelta(minutes=10),
    )
    run = CrawlRun.objects.create(
        status=CrawlRun.STATUS_RUNNING,
        active_slot=1,
        heartbeat_at=timezone.now() - timezone.timedelta(minutes=5),
    )

    spider = LumaSpider(crawl_run_id=run.id)
    state = spider._read_run_control()
    assert state == CrawlControl.STATE_RUNNING

    run.refresh_from_db()
    control.refresh_from_db()

    # Spider updated its own CrawlRun heartbeat
    assert (timezone.now() - run.heartbeat_at).total_seconds() < 2
    # Spider NEVER touched scheduler_heartbeat_at
    assert (timezone.now() - control.scheduler_heartbeat_at).total_seconds() > 500


@pytest.mark.django_db
def test_depth_limit_truncation_logging(caplog):
    """REQ-007A-07 / AC-007A-11: At max_depth, child relation enqueues are suppressed and logged."""
    import logging
    caplog.set_level(logging.INFO)

    spider = LumaSpider(max_depth=5)
    event_payload = {
        "luma_id": "evt-depth-test",
        "url": "https://luma.com/evt-depth-test",
        "country": "IN",
        "hosts": [{"luma_id": "usr-snowball-child", "slug": "snowballchild"}],
        "calendar_luma_id": "cal-snowball-child",
    }

    # At depth=5 (>= max_depth=5), relations must NOT be yielded
    items = list(spider._enqueue_event_relations(event_payload, "https://luma.com/parent-url", depth=5, is_backfilled=True))
    assert len(items) == 0
    assert "incomplete: depth limit hit for target" in caplog.text


@pytest.mark.django_db
def test_cursor_reset_on_400():
    """REQ-007A-06 / AC-007A-10: On first 400, spider resets cursor to restart from page 1 once; 2nd 400 marks failed."""
    target = CrawlTarget.objects.create(
        url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-400&period=past",
        kind=CrawlTarget.KIND_CALENDAR_HISTORY,
        luma_id="cal-400",
        cursor="expired_cursor_xyz",
        cursor_resets=0,
        status=CrawlTarget.STATUS_IN_PROGRESS,
    )

    spider = LumaSpider()
    mock_request = MagicMock()
    mock_request.url = target.url
    mock_request.meta = {
        "target_id": target.id,
        "target_url": target.url,
        "pagination_cursor": "expired_cursor_xyz",
        "sweep_route": "calendar",
        "sweep_api_id": "cal-400",
        "sweep_period": "past",
    }
    mock_request.copy.return_value = mock_request

    mock_response = MagicMock()
    mock_response.status = 400
    mock_response.text = '{"error": "Invalid pagination cursor"}'

    http_error = HttpError(mock_response)
    failure = Failure(http_error)
    failure.request = mock_request

    # 1. First 400: Resets cursor and increments cursor_resets to 1
    spider.errback(failure)
    target.refresh_from_db()
    assert target.cursor == ""
    assert target.cursor_resets == 1
    assert target.status == CrawlTarget.STATUS_PENDING

    # 2. Second 400: Exceeds reset limit, marks target failed
    target.status = CrawlTarget.STATUS_IN_PROGRESS
    target.save()
    mock_request.meta["cursor_resets"] = 1
    spider.errback(failure)
    target.refresh_from_db()
    assert target.status == CrawlTarget.STATUS_FAILED
    assert target.last_status_code == 400


@pytest.mark.django_db
def test_block_detector_middleware_trips_on_repeated_400(monkeypatch):
    """REQ-007A-06 / AC-007A-05: Repeated HTTP 400 responses trip the 3-error circuit breaker."""
    monkeypatch.setattr("time.sleep", lambda s: None)
    control = CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
    run = CrawlRun.objects.create(status=CrawlRun.STATUS_RUNNING, active_slot=1)

    crawler = MagicMock()
    crawler.signals.connect = MagicMock()
    middleware = BlockDetectorMiddleware(crawler)
    spider = LumaSpider(crawl_run_id=run.id)

    mock_req = MagicMock()
    mock_req.url = "https://api.luma.com/calendar/get-items?calendar_api_id=cal-cb&period=past"
    mock_req.meta = {"cursor_resets": 1, "is_cursor_pagination": True}

    mock_res_400 = MagicMock()
    mock_res_400.status = 400
    mock_res_400.body = b'{"error": "Repeated 400"}'

    # Simulate 3 repeated 400s
    for i in range(2):
        with pytest.raises(Exception):
            middleware.process_response(mock_req, mock_res_400, spider)

    with pytest.raises(Exception):  # IgnoreRequest raised on 3rd block
        middleware.process_response(mock_req, mock_res_400, spider)

    control.refresh_from_db()
    assert control.state == CrawlControl.STATE_PAUSED


def test_rate_limiter_off_peak_definition():
    """REQ-007A-03: Off-peak rate ceiling is 0.5 RPS; peak is 0.2 RPS."""
    from datetime import datetime as dt, timezone as dt_tz
    utc_off_peak = dt(2026, 11, 19, 3, 0, 0, tzinfo=dt_tz.utc)

    assert is_off_peak(utc_off_peak) is True
    assert get_backfill_rps_ceiling(utc_off_peak) == 0.5

