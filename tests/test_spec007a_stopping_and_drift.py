"""tests/test_spec007a_stopping_and_drift.py

Tests for:
1. Stopping rules: max_pages, event_cap, and request_budget (REQ-007A-04, REQ-007A-07).
2. Schema drift handling: defensive fallback parsing for legacy event shapes and SchemaObservation logging (REQ-007A-10).
"""
import pytest
from scrapy.http import Request, TextResponse

from crawler.items import EventItem
from crawler.learning import observe_schema_paths
from crawler.parsers.event import parse_event
from crawler.parsers.next_data import observe_paths
from crawler.parsers.sweep import parse_sweep_response
from crawler.spiders.luma import LumaSpider
from lumacrawl.models import CrawlTarget, SchemaObservation


@pytest.mark.django_db
def test_stopping_rules_max_pages(caplog):
    """REQ-007A-04 / REQ-007A-07: Spider stops when max_pages is reached and resets in-progress target to pending."""
    import logging
    caplog.set_level(logging.INFO)
    spider = LumaSpider(max_pages=1, scope="ALL")
    target = CrawlTarget.objects.create(
        url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-max-p&period=past",
        kind=CrawlTarget.KIND_CALENDAR_HISTORY,
        luma_id="cal-max-p",
        status=CrawlTarget.STATUS_IN_PROGRESS,
    )

    # Simulate fetching page 1
    spider._pages_fetched = 1
    api_data = {
        "entries": [
            {
                "api_id": "entry-1",
                "event": {"api_id": "evt-1", "name": "Event 1", "url": "evt-1"},
            }
        ],
        "has_more": True,
        "next_cursor": "cursor-p2",
    }
    req = Request(url=target.url)
    resp = TextResponse(
        url=target.url,
        status=200,
        headers={"Content-Type": b"application/json"},
        body=b"{}",
        encoding="utf-8",
        request=req,
    )
    resp.meta.update({
        "target_id": target.id,
        "sweep_route": "calendar",
        "sweep_api_id": "cal-max-p",
        "sweep_period": "past",
        "is_backfilled": True,
    })

    items = list(spider._handle_sweep_api(resp, api_data))

    # Event is yielded
    assert any(isinstance(i, EventItem) for i in items)
    # Next page request is NOT yielded because max_pages=1 is reached
    assert not any(isinstance(i, Request) for i in items)
    assert "max_pages=1 reached during sweep, stopping next page pagination" in caplog.text

    # Target retains stored cursor and status is reset to pending for next run
    target.refresh_from_db()
    assert target.cursor == "cursor-p2"
    assert target.status == CrawlTarget.STATUS_PENDING


@pytest.mark.django_db
def test_stopping_rules_per_calendar_page_cap(caplog):
    """Spider stops paginating a calendar when per_calendar_page_cap is reached, preserving cursor."""
    import logging
    caplog.set_level(logging.INFO)
    spider = LumaSpider(per_calendar_page_cap=2, scope="ALL")
    target = CrawlTarget.objects.create(
        url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-cap-test&period=past",
        kind=CrawlTarget.KIND_CALENDAR_HISTORY,
        luma_id="cal-cap-test",
        status=CrawlTarget.STATUS_IN_PROGRESS,
    )

    api_data = {
        "entries": [
            {
                "api_id": "entry-cap-1",
                "event": {"api_id": "evt-cap-1", "name": "Event Cap 1", "url": "evt-cap-1"},
            }
        ],
        "has_more": True,
        "next_cursor": "cursor-page-3",
    }
    req = Request(url=target.url)
    resp = TextResponse(
        url=target.url,
        status=200,
        headers={"Content-Type": b"application/json"},
        body=b"{}",
        encoding="utf-8",
        request=req,
    )
    # Simulate page 2 response
    resp.meta.update({
        "target_id": target.id,
        "sweep_route": "calendar",
        "sweep_api_id": "cal-cap-test",
        "sweep_period": "past",
        "sweep_page": 2,
        "is_backfilled": True,
    })

    items = list(spider._handle_sweep_api(resp, api_data))

    # Event is yielded
    assert any(isinstance(i, EventItem) for i in items)
    # Next page request is NOT yielded because per_calendar_page_cap=2 is reached
    assert not any(isinstance(i, Request) for i in items)
    assert "per_calendar_page_cap=2 reached for calendar cal-cap-test" in caplog.text

    # Target retains stored cursor and status is reset to pending for next batch
    target.refresh_from_db()
    assert target.cursor == "cursor-page-3"
    assert target.status == CrawlTarget.STATUS_PENDING

    # Verify that the capped calendar is not re-claimed in subsequent batch claims in the same run
    subsequent_requests = list(spider._claim_and_yield_batch())
    assert not any(req.meta.get("sweep_api_id") == "cal-cap-test" for req in subsequent_requests)


@pytest.mark.django_db
def test_stopping_rules_event_cap(caplog):
    """REQ-007A-04 / REQ-007A-07: Spider stops when event_cap is reached and saves cursor for next run."""
    import logging
    caplog.set_level(logging.INFO)
    spider = LumaSpider(event_cap=2, scope="ALL")
    target = CrawlTarget.objects.create(
        url="https://api.luma.com/calendar/get-items?calendar_api_id=cal-evt-cap&period=past",
        kind=CrawlTarget.KIND_CALENDAR_HISTORY,
        luma_id="cal-evt-cap",
        status=CrawlTarget.STATUS_IN_PROGRESS,
    )

    api_data = {
        "entries": [
            {"api_id": "e-1", "event": {"api_id": "evt-c1", "name": "Event 1", "url": "evt-c1"}},
            {"api_id": "e-2", "event": {"api_id": "evt-c2", "name": "Event 2", "url": "evt-c2"}},
        ],
        "has_more": True,
        "next_cursor": "cursor-after-2-events",
    }
    req = Request(url=target.url)
    resp = TextResponse(
        url=target.url,
        status=200,
        headers={"Content-Type": b"application/json"},
        body=b"{}",
        encoding="utf-8",
        request=req,
    )
    resp.meta.update({
        "target_id": target.id,
        "sweep_route": "calendar",
        "sweep_api_id": "cal-evt-cap",
        "sweep_period": "past",
        "is_backfilled": True,
    })

    items = list(spider._handle_sweep_api(resp, api_data))

    # Both events yielded
    assert spider._new_events == 2
    # Next page request NOT yielded because event_cap=2 was reached
    assert not any(isinstance(i, Request) for i in items)
    assert "event_cap=2 reached during sweep" in caplog.text

    # Target retains cursor and resets to pending
    target.refresh_from_db()
    assert target.cursor == "cursor-after-2-events"
    assert target.status == CrawlTarget.STATUS_PENDING


@pytest.mark.django_db
def test_stopping_rules_request_budget(caplog):
    """REQ-007A-04: Spider enforces request_budget ceiling and automatically releases remaining claimed targets back to pending."""
    import logging
    caplog.set_level(logging.INFO)
    spider = LumaSpider(request_budget=3)

    # Seed 10 targets
    for i in range(10):
        CrawlTarget.objects.create(
            url=f"https://luma.com/target-{i}",
            kind=CrawlTarget.KIND_EVENT,
            country="IN",
            priority=50,
            status=CrawlTarget.STATUS_PENDING,
        )

    # Claim batch with request_budget=3
    requests = list(spider._claim_and_yield_batch())
    assert len(requests) == 3
    assert spider._requests_issued == 3
    assert "request_budget=3 reached" in caplog.text

    # The 3 yielded targets are in_progress, but the 7 remaining claimed targets were automatically released to pending
    assert CrawlTarget.objects.filter(status=CrawlTarget.STATUS_PENDING).count() == 7
    assert CrawlTarget.objects.filter(status=CrawlTarget.STATUS_IN_PROGRESS).count() == 3

    # Subsequent claim yields 0 requests because budget is exhausted
    subsequent_requests = list(spider._claim_and_yield_batch())
    assert len(subsequent_requests) == 0

    # On spider close, all remaining in_progress targets are automatically released
    spider.spider_closed(spider, reason="closespider_pagecount")
    assert CrawlTarget.objects.filter(status=CrawlTarget.STATUS_IN_PROGRESS).count() == 0
    assert CrawlTarget.objects.filter(status=CrawlTarget.STATUS_PENDING).count() == 10


@pytest.mark.django_db
def test_schema_drift_legacy_event_tolerance_and_observation():
    """REQ-007A-10: Defensive parsing for legacy JSON shapes and schema path recording in SchemaObservation."""
    # Synthetic legacy event payload with legacy keys:
    # - "event_type": "offline" instead of "location_type"
    # - "title": "Old Bangalore Tech Meetup" instead of "name"
    # - "starts_at": "2023-01-15T10:00:00Z" instead of "start_at"
    # - "ends_at": "2023-01-15T12:00:00Z" instead of "end_at"
    # - "max_attendees": 50 instead of "capacity"
    # - "time_zone": "Asia/Kolkata" instead of "timezone"
    # - Flat root "latitude" and "longitude" instead of nested geo/coordinate
    # - Missing geo_address_info, ticket_types, tags, categories
    legacy_next_data = {
        "props": {
            "pageProps": {
                "initialData": {
                    "data": {
                        "event": {
                            "id": "evt-legacy-2023",
                            "title": "Old Bangalore Tech Meetup",
                            "event_url": "https://lu.ma/legacy-2023",
                            "event_type": "offline",
                            "starts_at": "2023-01-15T10:00:00Z",
                            "ends_at": "2023-01-15T12:00:00Z",
                            "time_zone": "Asia/Kolkata",
                            "max_attendees": 50,
                            "latitude": 12.9716,
                            "longitude": 77.5946,
                            "venue_name": "Old Tech Hub",
                            "address": "MG Road, Bengaluru",
                            "country_code": "IN",
                        }
                    }
                }
            }
        }
    }

    # 1. Path observation records schema paths
    paths = observe_paths(legacy_next_data)
    observe_schema_paths(paths, "event")

    # Assert paths were stored in SchemaObservation
    assert SchemaObservation.objects.filter(page_kind="event").exists()
    assert SchemaObservation.objects.filter(
        page_kind="event", path__contains="props.pageProps.initialData.data.event.event_type"
    ).exists()
    assert SchemaObservation.objects.filter(
        page_kind="event", path__contains="props.pageProps.initialData.data.event.title"
    ).exists()

    # 2. Defensive event parsing succeeds without error
    parsed = parse_event(legacy_next_data)
    assert parsed["luma_id"] == "evt-legacy-2023"
    assert parsed["name"] == "Old Bangalore Tech Meetup"  # Fallback to title
    assert parsed["location_type"] == "offline"  # Fallback to event_type
    assert parsed["timezone"] == "Asia/Kolkata"  # Fallback to time_zone
    assert parsed["capacity"] == 50  # Fallback to max_attendees
    assert parsed["lat"] == 12.9716
    assert parsed["lng"] == 77.5946
    assert parsed["country"] == "IN"
    # Missing fields default cleanly to null/empty without crash
    assert parsed["categories"] == []
    assert parsed["tags"] == []
    assert parsed["calendar_luma_id"] is None


@pytest.mark.django_db
def test_schema_drift_legacy_sweep_entry_tolerance():
    """REQ-007A-10: parse_sweep_response handles legacy list shapes tolerantly."""
    legacy_sweep_data = {
        "entries": [
            {
                "api_id": "calev-legacy-1",
                "event": {
                    "id": "evt-sweep-legacy",
                    "title": "Legacy Swept Gathering",
                    "url": "legacy-sweep",
                    "event_type": "independent",
                    "start_at": "2023-05-10T14:00:00.000Z",
                    "calendar_api_id": "cal-legacy-owner",
                    # No geo_address_info, no coordinate dict
                },
            }
        ],
        "has_more": False,
        "next_cursor": None,
    }

    result = parse_sweep_response(legacy_sweep_data, "calendar", is_backfilled=True)
    assert len(result["events"]) == 1
    event = result["events"][0]

    assert event["luma_id"] == "evt-sweep-legacy"
    assert event["name"] == "Legacy Swept Gathering"
    assert event["location_type"] == "independent"
    assert event["is_backfilled"] is True
    assert event["lat"] is None
    assert event["lng"] is None
    assert event["address"] == ""
