"""Tests for redesigned quick_refresh (--only upcoming) job."""

import json
from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from django.utils import timezone
from scrapy.http import HtmlResponse, Request
from scrapy.spidermiddlewares.httperror import HttpError
from twisted.python.failure import Failure

from crawler.spiders.luma import LumaSpider
from lumacrawl.models import CrawlRun, Event, Host, RunProfile


@pytest.mark.django_db
def test_upcoming_yields_60d_calendars_and_14d_events():
    """--only upcoming queues period=upcoming for 60-day calendars and detail requests for 14-day events."""
    now = timezone.now()
    cal_ok = Host.objects.create(luma_id="cal-up-ok", name="Active Cal")
    cal_restricted = Host.objects.create(luma_id="cal-up-restr", name="Restricted Cal", is_restricted=True)
    cal_old = Host.objects.create(luma_id="cal-up-old", name="Old Cal")

    ev_10d = Event.objects.create(
        luma_id="evt-10d",
        url="https://lu.ma/evt-10d",
        name="10d Event",
        calendar=cal_ok,
        start_at=now + timedelta(days=10),
        country="IN",
    )
    ev_40d = Event.objects.create(
        luma_id="evt-40d",
        url="https://lu.ma/evt-40d",
        name="40d Event",
        calendar=cal_ok,
        start_at=now + timedelta(days=40),
        country="IN",
    )
    Event.objects.create(
        luma_id="evt-10d-restr",
        url="https://lu.ma/evt-10d-restr",
        name="Restricted Event",
        calendar=cal_restricted,
        start_at=now + timedelta(days=10),
        country="IN",
    )
    Event.objects.create(
        luma_id="evt-90d",
        url="https://lu.ma/evt-90d",
        name="90d Event",
        calendar=cal_old,
        start_at=now + timedelta(days=90),
        country="IN",
    )

    spider = LumaSpider(only="upcoming", request_budget=300)
    reqs = list(spider._claim_and_yield_batch())

    cal_urls = [r.url for r in reqs if r.meta.get("sweep_route") == "calendar"]
    ev_urls = [r.url for r in reqs if r.meta.get("upcoming_event_id")]

    assert len(cal_urls) == 1
    assert "calendar_api_id=cal-up-ok" in cal_urls[0]
    assert "period=future" in cal_urls[0]

    # evt-10d and evt-10d-restr are within 14 days (evt-40d is > 14 days)
    assert ev_10d.url in ev_urls
    assert ev_40d.url not in ev_urls

    # Subsequent calls do not fall through to CrawlTarget
    assert list(spider._claim_and_yield_batch()) == []


@pytest.mark.django_db
def test_upcoming_404_marks_event_cancelled_and_reports():
    """HTTP 404 on an upcoming event detail re-fetch marks is_removed=True and increments cancelled count."""
    now = timezone.now()
    ev = Event.objects.create(
        luma_id="evt-cancel-404",
        url="https://lu.ma/evt-cancel-404",
        name="Cancelled Event",
        start_at=now + timedelta(days=3),
        country="IN",
    )
    profile = RunProfile.objects.get(slug="quick_refresh")
    run = CrawlRun.objects.create(profile=profile, status=CrawlRun.STATUS_RUNNING, active_slot=1)
    spider = LumaSpider(only="upcoming", crawl_run_id=run.pk)

    req = Request(url=ev.url, meta={"upcoming_event_id": ev.pk, "upcoming_mode": True})
    resp = HtmlResponse(url=ev.url, status=404, request=req)
    failure = Failure(HttpError(resp, "Not Found"))

    spider._on_upcoming_error(failure)
    spider._finish_crawl_run()

    ev.refresh_from_db()
    run.refresh_from_db()
    assert ev.is_removed is True
    assert spider._cancelled_events == 1
    assert run.stats["events_cancelled"] == 1
    assert "cancelled events: 1" in run.report_text


@pytest.mark.django_db
def test_upcoming_sweep_counts_new_updated_and_cancelled():
    """_parse_sweep_page in upcoming_mode counts new, updated, and cancelled events accurately."""
    now = timezone.now()
    cal = Host.objects.create(luma_id="cal-up-sweep", name="Sweep Cal")
    existing_ev = Event.objects.create(
        luma_id="evt-existing",
        url="https://lu.ma/evt-existing",
        name="Existing",
        calendar=cal,
        start_at=now + timedelta(days=20),
        country="IN",
        content_hash="old-hash",
    )
    cancelled_ev = Event.objects.create(
        luma_id="evt-cancelled",
        url="https://lu.ma/evt-cancelled",
        name="To Cancel",
        calendar=cal,
        start_at=now + timedelta(days=25),
        country="IN",
        content_hash="old-hash-2",
    )

    spider = LumaSpider(only="upcoming")
    payload = {
        "entries": [
            {
                "event": {
                    "api_id": "evt-existing",
                    "name": "Existing Updated",
                    "url": "evt-existing",
                    "start_at": (now + timedelta(days=20)).isoformat(),
                    "timezone": "Asia/Kolkata",
                    "geo_address_info": {"country": "India", "city": "Bengaluru"},
                }
            },
            {
                "event": {
                    "api_id": "evt-brand-new",
                    "name": "Brand New",
                    "url": "evt-brand-new",
                    "start_at": (now + timedelta(days=22)).isoformat(),
                    "timezone": "Asia/Kolkata",
                    "geo_address_info": {"country": "India", "city": "Mumbai"},
                }
            },
            {
                "event": {
                    "api_id": "evt-cancelled",
                    "name": "To Cancel",
                    "url": "evt-cancelled",
                    "visibility": "cancelled",
                    "start_at": (now + timedelta(days=25)).isoformat(),
                    "timezone": "Asia/Kolkata",
                    "geo_address_info": {"country": "India", "city": "Delhi"},
                }
            },
        ],
        "has_more": False,
    }
    req = Request(
        url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-up-sweep&period=upcoming",
        meta={
            "sweep_route": "calendar",
            "sweep_api_id": "cal-up-sweep",
            "sweep_period": "upcoming",
            "sweep_page": 1,
            "upcoming_mode": True,
        },
    )
    resp = HtmlResponse(url=req.url, status=200, body=json.dumps(payload).encode("utf-8"), request=req)
    list(spider._handle_sweep_api(resp, payload))

    cancelled_ev.refresh_from_db()
    assert spider._new_events == 1
    assert spider._changed_events == 1


@pytest.mark.django_db
def test_upcoming_drains_up_to_30_pending_calendar_history():
    """--only upcoming also claims and yields up to 30 pending calendar_history targets."""
    from lumacrawl.models import CrawlTarget

    for i in range(35):
        CrawlTarget.objects.create(
            url=f"https://api.luma.com/calendar/get-items?calendar_api_id=cal-drain-{i}&period=past",
            kind=CrawlTarget.KIND_CALENDAR_HISTORY,
            luma_id=f"cal-drain-{i}",
            status=CrawlTarget.STATUS_PENDING,
            priority=-10,
        )

    spider = LumaSpider(only="upcoming", request_budget=300)
    reqs = list(spider._claim_and_yield_batch())
    past_reqs = [r for r in reqs if r.meta.get("sweep_period") == "past"]
    assert len(past_reqs) == 30
    assert CrawlTarget.objects.filter(kind=CrawlTarget.KIND_CALENDAR_HISTORY, status=CrawlTarget.STATUS_IN_PROGRESS).count() == 30
    assert CrawlTarget.objects.filter(kind=CrawlTarget.KIND_CALENDAR_HISTORY, status=CrawlTarget.STATUS_PENDING).count() == 5
    assert spider._cancelled_events == 1
    assert cancelled_ev.is_removed is True


@pytest.mark.django_db
def test_pipeline_counts_actual_inserts_only():
    """EventPipeline increments spider._new_events only on actual DB inserts, not updates or duplicates."""
    from crawler.items import EventItem
    from crawler.pipelines import EventPipeline

    spider = LumaSpider(scope="ALL")
    pipeline = EventPipeline()
    pipeline.open_spider(spider)

    item1 = EventItem(luma_id="evt-pipe-1", name="Event 1", url="https://lu.ma/evt-pipe-1", country="IN", raw_json={"id": "evt-pipe-1", "v": 1})
    item1_dup = EventItem(luma_id="evt-pipe-1", name="Event 1", url="https://lu.ma/evt-pipe-1", country="IN", raw_json={"id": "evt-pipe-1", "v": 1})
    item1_upd = EventItem(luma_id="evt-pipe-1", name="Event 1 Updated", url="https://lu.ma/evt-pipe-1", country="IN", raw_json={"id": "evt-pipe-1", "v": 2})

    pipeline.process_item(item1, spider)
    pipeline.process_item(item1_dup, spider)
    pipeline.process_item(item1_upd, spider)

    assert spider._new_events == 1
    assert spider._changed_events == 1


@pytest.mark.django_db
def test_upcoming_drains_up_to_30_pending_calendar_history():
    """--only upcoming also claims and yields up to 30 pending calendar_history targets."""
    from lumacrawl.models import CrawlTarget

    for i in range(35):
        CrawlTarget.objects.create(
            url=f"https://api.luma.com/calendar/get-items?calendar_api_id=cal-drain-{i}&period=past",
            kind=CrawlTarget.KIND_CALENDAR_HISTORY,
            luma_id=f"cal-drain-{i}",
            status=CrawlTarget.STATUS_PENDING,
            priority=-10,
        )

    spider = LumaSpider(only="upcoming", request_budget=300)
    reqs = list(spider._claim_and_yield_batch())
    past_reqs = [r for r in reqs if r.meta.get("sweep_period") == "past"]
    assert len(past_reqs) == 30
    assert CrawlTarget.objects.filter(kind=CrawlTarget.KIND_CALENDAR_HISTORY, status=CrawlTarget.STATUS_IN_PROGRESS).count() == 30
    assert CrawlTarget.objects.filter(kind=CrawlTarget.KIND_CALENDAR_HISTORY, status=CrawlTarget.STATUS_PENDING).count() == 5
