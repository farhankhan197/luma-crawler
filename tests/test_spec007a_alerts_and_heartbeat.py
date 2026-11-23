"""tests/test_spec007a_alerts_and_heartbeat.py

Tests for:
1. Independent scheduler heartbeat advancement during a backfill run without false alerts (REQ-007A-03, AC-007A-04).
2. Circuit breaker pause and alert dispatch across HTTP 429, 403, and repeated 400 responses (REQ-007A-06, AC-007A-05).
"""
from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from django.utils import timezone
from scrapy.exceptions import IgnoreRequest

from accounts.models import AuditLog
from crawler.middlewares import BlockDetectorMiddleware
from crawler.spiders.luma import LumaSpider
from lumacrawl.models import CrawlControl, CrawlRun, CrawlTarget
from lumacrawl.run_control import scheduler_tick


@pytest.mark.django_db
def test_scheduler_heartbeat_advances_during_backfill_crawl():
    """REQ-007A-03 / AC-007A-04: Spider updates CrawlRun.heartbeat_at only; scheduler_tick updates CrawlControl independently."""
    t0 = timezone.now() - timedelta(minutes=5)
    control = CrawlControl.objects.create(
        pk=1,
        state=CrawlControl.STATE_RUNNING,
        scheduler_heartbeat_at=t0,
    )
    run = CrawlRun.objects.create(
        status=CrawlRun.STATUS_RUNNING,
        active_slot=1,
        heartbeat_at=t0,
    )

    # 1. Backfill crawl runs an iteration: spider updates its own run heartbeat
    spider = LumaSpider(crawl_run_id=run.id)
    # Seed 1 target so batch claim executes
    CrawlTarget.objects.create(
        url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-hb&period=past",
        kind=CrawlTarget.KIND_CALENDAR_HISTORY,
        luma_id="cal-hb",
        status=CrawlTarget.STATUS_PENDING,
        priority=-10,
    )
    list(spider._claim_and_yield_batch())

    run.refresh_from_db()
    control.refresh_from_db()

    # Spider updated CrawlRun.heartbeat_at
    assert run.heartbeat_at > t0
    # Spider NEVER touched scheduler_heartbeat_at
    assert control.scheduler_heartbeat_at == t0

    # 2. Scheduler ticks on its own timer: advances scheduler_heartbeat_at
    t_tick = timezone.now()
    scheduler_tick(now=t_tick)

    control.refresh_from_db()
    run.refresh_from_db()

    # Scheduler heartbeat has advanced independently
    assert control.scheduler_heartbeat_at == t_tick
    # Active run remains running without false alerts
    assert run.status == CrawlRun.STATUS_RUNNING


@pytest.mark.django_db
def test_pause_alert_fires_on_http_429(monkeypatch):
    """AC-007A-05: 3 consecutive HTTP 429 errors trip circuit breaker, pause crawl, and dispatch alert."""
    monkeypatch.setattr("time.sleep", lambda s: None)
    control = CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
    run = CrawlRun.objects.create(status=CrawlRun.STATUS_RUNNING, active_slot=1)

    crawler = MagicMock()
    crawler.signals.connect = MagicMock()
    middleware = BlockDetectorMiddleware(crawler)
    spider = LumaSpider(crawl_run_id=run.id)

    mock_req = MagicMock()
    mock_req.url = "https://api.luma.com/calendar/get-items?calendar_api_id=cal-429&period=past"
    mock_req.meta = {}

    mock_res_429 = MagicMock()
    mock_res_429.status = 429
    mock_res_429.body = b'{"error": "Too Many Requests"}'

    # 2 non-terminal backoffs
    for _ in range(2):
        with pytest.raises(IgnoreRequest):
            middleware.process_response(mock_req, mock_res_429, spider)

    # 3rd consecutive 429 trips circuit breaker and pauses the crawl run
    with pytest.raises(IgnoreRequest):
        middleware.process_response(mock_req, mock_res_429, spider)

    control.refresh_from_db()
    run.refresh_from_db()

    assert control.state == CrawlControl.STATE_PAUSED
    assert control.pause_reason == "HTTP 429"
    assert run.status == CrawlRun.STATUS_PAUSED
    assert any("Crawl paused after a block signal: HTTP 429" in evt for evt in (run.events or []))

    # Audit log alert was dispatched
    log = AuditLog.objects.filter(action="crawler.run_paused").first()
    assert log is not None
    assert log.metadata.get("reason") == "HTTP 429"
    assert log.metadata.get("source") == "block_signal"


@pytest.mark.django_db
def test_pause_alert_fires_on_http_403(monkeypatch):
    """AC-007A-05: 3 consecutive HTTP 403 errors trip circuit breaker, pause crawl, and dispatch alert."""
    monkeypatch.setattr("time.sleep", lambda s: None)
    control = CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
    run = CrawlRun.objects.create(status=CrawlRun.STATUS_RUNNING, active_slot=1)

    crawler = MagicMock()
    crawler.signals.connect = MagicMock()
    middleware = BlockDetectorMiddleware(crawler)
    spider = LumaSpider(crawl_run_id=run.id)

    mock_req = MagicMock()
    mock_req.url = "https://api.luma.com/calendar/get-items?calendar_api_id=cal-403&period=past"
    mock_req.meta = {}

    mock_res_403 = MagicMock()
    mock_res_403.status = 403
    mock_res_403.body = b'{"error": "Forbidden"}'

    for _ in range(2):
        with pytest.raises(IgnoreRequest):
            middleware.process_response(mock_req, mock_res_403, spider)

    with pytest.raises(IgnoreRequest):
        middleware.process_response(mock_req, mock_res_403, spider)

    control.refresh_from_db()
    run.refresh_from_db()

    assert control.state == CrawlControl.STATE_PAUSED
    assert control.pause_reason == "HTTP 403"
    assert run.status == CrawlRun.STATUS_PAUSED

    log = AuditLog.objects.filter(action="crawler.run_paused").first()
    assert log is not None
    assert log.metadata.get("reason") == "HTTP 403"


@pytest.mark.django_db
def test_pause_alert_fires_on_repeated_400(monkeypatch):
    """AC-007A-05: 3 consecutive repeated HTTP 400 cursor rejection errors trip circuit breaker and pause crawl."""
    monkeypatch.setattr("time.sleep", lambda s: None)
    control = CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
    run = CrawlRun.objects.create(status=CrawlRun.STATUS_RUNNING, active_slot=1)

    crawler = MagicMock()
    crawler.signals.connect = MagicMock()
    middleware = BlockDetectorMiddleware(crawler)
    spider = LumaSpider(crawl_run_id=run.id)

    mock_req = MagicMock()
    mock_req.url = "https://api.luma.com/calendar/get-items?calendar_api_id=cal-400-cb&period=past"
    # request has cursor_resets >= 1 to signal repeated 400 cursor rejection
    mock_req.meta = {"cursor_resets": 1, "is_cursor_pagination": True}

    mock_res_400 = MagicMock()
    mock_res_400.status = 400
    mock_res_400.body = b'{"error": "Invalid pagination cursor"}'

    for _ in range(2):
        with pytest.raises(IgnoreRequest):
            middleware.process_response(mock_req, mock_res_400, spider)

    with pytest.raises(IgnoreRequest):
        middleware.process_response(mock_req, mock_res_400, spider)

    control.refresh_from_db()
    run.refresh_from_db()

    assert control.state == CrawlControl.STATE_PAUSED
    assert "repeated HTTP 400" in control.pause_reason
    assert run.status == CrawlRun.STATUS_PAUSED

    log = AuditLog.objects.filter(action="crawler.run_paused").first()
    assert log is not None
    assert "repeated HTTP 400" in log.metadata.get("reason", "")


@pytest.mark.django_db
def test_pause_on_high_median_latency():
    """Stop rule: pause the run if the median latency of the last 20 requests exceeds 3 seconds."""
    control = CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
    run = CrawlRun.objects.create(status=CrawlRun.STATUS_RUNNING, active_slot=1)

    crawler = MagicMock()
    crawler.signals.connect = MagicMock()
    middleware = BlockDetectorMiddleware(crawler)
    spider = LumaSpider(crawl_run_id=run.id)

    mock_req = MagicMock()
    mock_req.url = "https://api.luma.com/calendar/get-items?calendar_api_id=cal-lat&period=past"

    # Send 19 responses with 3.5s download_latency -> should not trigger yet
    for _ in range(19):
        mock_res = MagicMock()
        mock_res.status = 200
        mock_res.headers = {b"Content-Type": b"application/json"}
        mock_res.body = b'{"entries": []}'
        mock_res.meta = {"download_latency": 3.5}
        res = middleware.process_response(mock_req, mock_res, spider)
        assert res is mock_res

    control.refresh_from_db()
    assert control.state == CrawlControl.STATE_RUNNING

    # 20th response with 3.2s download_latency -> median is 3.5s > 3.0s -> trips stop rule
    mock_res_20 = MagicMock()
    mock_res_20.status = 200
    mock_res_20.headers = {b"Content-Type": b"application/json"}
    mock_res_20.body = b'{"entries": []}'
    mock_res_20.meta = {"download_latency": 3.2}

    with pytest.raises(IgnoreRequest, match="Crawl paused due to high latency"):
        middleware.process_response(mock_req, mock_res_20, spider)

    control.refresh_from_db()
    run.refresh_from_db()

    assert control.state == CrawlControl.STATE_PAUSED
    assert "High latency stop rule" in control.pause_reason
    assert "exceeds 3.0s threshold" in control.pause_reason
    assert run.status == CrawlRun.STATUS_PAUSED


@pytest.mark.django_db
def test_no_pause_when_median_latency_below_threshold():
    """Verify that when the median of the last 20 requests is <= 3.0s, no pause occurs."""
    control = CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
    run = CrawlRun.objects.create(status=CrawlRun.STATUS_RUNNING, active_slot=1)

    crawler = MagicMock()
    crawler.signals.connect = MagicMock()
    middleware = BlockDetectorMiddleware(crawler)
    spider = LumaSpider(crawl_run_id=run.id)

    mock_req = MagicMock()
    mock_req.url = "https://api.luma.com/calendar/get-items?calendar_api_id=cal-ok&period=past"

    # 10 fast requests (0.5s) and 10 slower requests (4.0s) -> sorted: 10 of 0.5, 10 of 4.0 -> median is 2.25s (< 3.0s)
    latencies = [0.5] * 10 + [4.0] * 10
    for lat in latencies:
        mock_res = MagicMock()
        mock_res.status = 200
        mock_res.headers = {b"Content-Type": b"application/json"}
        mock_res.body = b'{"entries": []}'
        mock_res.meta = {"download_latency": lat}
        res = middleware.process_response(mock_req, mock_res, spider)
        assert res is mock_res

    control.refresh_from_db()
    run.refresh_from_db()
    assert control.state == CrawlControl.STATE_RUNNING
    assert run.status == CrawlRun.STATUS_RUNNING

