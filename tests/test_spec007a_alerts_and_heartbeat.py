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
def test_tail_latency_stop_rule_p90_exceeds_10s():
    """Stop rule: pause the run if p90 of the last 20 requests exceeds 10 seconds."""
    control = CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
    run = CrawlRun.objects.create(status=CrawlRun.STATUS_RUNNING, active_slot=1)

    crawler = MagicMock()
    crawler.signals.connect = MagicMock()
    middleware = BlockDetectorMiddleware(crawler)
    spider = LumaSpider(crawl_run_id=run.id)

    mock_req = MagicMock()
    mock_req.url = "https://api.luma.com/calendar/get-items?calendar_api_id=cal-p90&period=past"

    # 17 fast requests (1.0s) and 2 slow requests (12.0s) -> 19 requests total
    for _ in range(17):
        mock_res = MagicMock(status=200, headers={b"Content-Type": b"application/json"}, body=b'{"entries": []}', meta={"download_latency": 1.0})
        res = middleware.process_response(mock_req, mock_res, spider)
        assert res is mock_res

    for _ in range(2):
        mock_res = MagicMock(status=200, headers={b"Content-Type": b"application/json"}, body=b'{"entries": []}', meta={"download_latency": 12.0})
        res = middleware.process_response(mock_req, mock_res, spider)
        assert res is mock_res

    control.refresh_from_db()
    assert control.state == CrawlControl.STATE_RUNNING

    # 20th request with 14.0s -> sorted: 17 of 1.0s, 12.0s, 12.0s, 14.0s -> index 18 is 12.0s > 10.0s -> trips rule
    mock_res_20 = MagicMock(status=200, headers={b"Content-Type": b"application/json"}, body=b'{"entries": []}', meta={"download_latency": 14.0})
    with pytest.raises(IgnoreRequest, match="Crawl paused due to tail latency"):
        middleware.process_response(mock_req, mock_res_20, spider)

    control.refresh_from_db()
    run.refresh_from_db()
    assert control.state == CrawlControl.STATE_PAUSED
    assert "p90 latency" in control.pause_reason
    assert "exceeds 10.0s threshold" in control.pause_reason
    assert run.status == CrawlRun.STATUS_PAUSED


@pytest.mark.django_db
def test_tail_latency_stop_rule_three_requests_exceed_30s():
    """Stop rule: pause the run if three requests exceed 30 seconds."""
    control = CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
    run = CrawlRun.objects.create(status=CrawlRun.STATUS_RUNNING, active_slot=1)

    crawler = MagicMock()
    crawler.signals.connect = MagicMock()
    middleware = BlockDetectorMiddleware(crawler)
    spider = LumaSpider(crawl_run_id=run.id)

    mock_req = MagicMock(url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-30s&period=past")

    # Send 2 requests exceeding 30s + some normal requests
    for _ in range(5):
        middleware.process_response(mock_req, MagicMock(status=200, headers={b"Content-Type": b"application/json"}, body=b'{}', meta={"download_latency": 0.5}), spider)
    middleware.process_response(mock_req, MagicMock(status=200, headers={b"Content-Type": b"application/json"}, body=b'{}', meta={"download_latency": 32.0}), spider)
    middleware.process_response(mock_req, MagicMock(status=200, headers={b"Content-Type": b"application/json"}, body=b'{}', meta={"download_latency": 45.0}), spider)

    control.refresh_from_db()
    assert control.state == CrawlControl.STATE_RUNNING

    # 3rd request exceeding 30s -> trips the rule
    mock_res_3rd = MagicMock(status=200, headers={b"Content-Type": b"application/json"}, body=b'{}', meta={"download_latency": 31.5})
    with pytest.raises(IgnoreRequest, match="Crawl paused due to tail latency"):
        middleware.process_response(mock_req, mock_res_3rd, spider)

    control.refresh_from_db()
    run.refresh_from_db()
    assert control.state == CrawlControl.STATE_PAUSED
    assert "exceeded 30.0s" in control.pause_reason
    assert run.status == CrawlRun.STATUS_PAUSED


@pytest.mark.django_db
def test_tail_latency_stop_rule_with_batch4_slow_tail():
    """Verify that the tail latency stop rule trips when fed the exact Batch 4 slow tail latencies."""
    control = CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
    run = CrawlRun.objects.create(status=CrawlRun.STATUS_RUNNING, active_slot=1)

    crawler = MagicMock()
    crawler.signals.connect = MagicMock()
    middleware = BlockDetectorMiddleware(crawler)
    spider = LumaSpider(crawl_run_id=run.id)

    # Actual last 20 requests latencies from Batch 4 log (in seconds)
    batch4_tail = [
        4.297, 1.468, 13.735, 8.391, 6.031, 0.422, 9.203, 18.234, 0.468, 0.516,
        0.610, 1.297, 0.750, 0.297, 70.688, 53.297, 31.219, 0.703, 23.141, 0.985,
    ]

    mock_req = MagicMock(url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-b4&period=past")

    # Feed the sequence up to the request that triggers the stop rule (at index 16: 31.219s is the 3rd > 30s)
    tripped = False
    for i, lat in enumerate(batch4_tail):
        mock_res = MagicMock(status=200, headers={b"Content-Type": b"application/json"}, body=b'{}', meta={"download_latency": lat})
        try:
            middleware.process_response(mock_req, mock_res, spider)
        except IgnoreRequest:
            tripped = True
            break

    assert tripped is True
    control.refresh_from_db()
    run.refresh_from_db()
    assert control.state == CrawlControl.STATE_PAUSED
    assert run.status == CrawlRun.STATUS_PAUSED
    assert "Tail latency stop rule" in control.pause_reason


@pytest.mark.django_db
def test_no_pause_when_tail_latency_normal():
    """Verify that normal sub-second / healthy requests do not trip the tail rule."""
    control = CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
    run = CrawlRun.objects.create(status=CrawlRun.STATUS_RUNNING, active_slot=1)

    crawler = MagicMock()
    crawler.signals.connect = MagicMock()
    middleware = BlockDetectorMiddleware(crawler)
    spider = LumaSpider(crawl_run_id=run.id)

    mock_req = MagicMock(url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-healthy&period=past")
    for _ in range(25):
        mock_res = MagicMock(status=200, headers={b"Content-Type": b"application/json"}, body=b'{}', meta={"download_latency": 0.35})
        res = middleware.process_response(mock_req, mock_res, spider)
        assert res is mock_res

    control.refresh_from_db()
    run.refresh_from_db()
    assert control.state == CrawlControl.STATE_RUNNING
    assert run.status == CrawlRun.STATUS_RUNNING


@pytest.mark.django_db
def test_failed_run_sends_real_alert_email_and_webhook(settings):
    """Verify finish_run(STATUS_FAILED) sends a real alert email and real HTTP POST webhook."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from django.core import mail
    from lumacrawl.models import RunProfile
    from lumacrawl.run_control import finish_run

    received = []

    class WebhookHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length).decode("utf-8")
            received.append({
                "path": self.path,
                "headers": dict(self.headers),
                "payload": json.loads(body),
            })
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, format, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), WebhookHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()

    try:
        settings.ALERT_EMAIL_RECIPIENTS = ["ops@example.com"]
        settings.ALERT_WEBHOOK_URL = f"http://127.0.0.1:{port}/webhook"
        mail.outbox.clear()

        CrawlControl.objects.create(pk=1, state=CrawlControl.STATE_RUNNING)
        profile, _ = RunProfile.objects.get_or_create(
            slug="quick_refresh",
            defaults={"name": "Quick refresh", "options": {"only": "calendars"}},
        )
        run = CrawlRun.objects.create(
            profile=profile,
            status=CrawlRun.STATUS_RUNNING,
            active_slot=1,
            scope="IN",
            online_event_rule="strict",
        )

        finish_run(
            run_id=run.pk,
            status=CrawlRun.STATUS_FAILED,
            message="Simulated spider crash: exit code 1",
        )
        thread.join(timeout=5)
    finally:
        server.server_close()

    run.refresh_from_db()
    assert run.status == CrawlRun.STATUS_FAILED

    assert len(mail.outbox) == 1
    email_msg = mail.outbox[0]
    assert email_msg.subject == f"[LumaCrawler Alert] Crawl run #{run.pk} failed"
    assert email_msg.to == ["ops@example.com"]
    assert "Severity: ALERT" in email_msg.body
    assert "Kind: run_failed" in email_msg.body
    assert "Simulated spider crash: exit code 1" in email_msg.body

    assert len(received) == 1
    payload = received[0]["payload"]
    assert payload["kind"] == "run_failed"
    assert payload["title"] == f"Crawl run #{run.pk} failed"
    assert payload["message"] == "Simulated spider crash: exit code 1"
    assert payload["metadata"] == {"run_id": run.pk, "profile": "quick_refresh"}


