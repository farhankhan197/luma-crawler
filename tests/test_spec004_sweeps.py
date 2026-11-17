"""Spec 004 host-sweep parsing, merging and spider routing tests."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from crawler.items import EventItem, FrontierItem
from crawler.parsers.host import parse_calendar, parse_host
from crawler.parsers.sweep import parse_list_entry, parse_sweep_response
from crawler.spiders.luma import LumaSpider
from crawler.urls import host_sweep_api_url
from lumacrawl.models import Event, EventHost, Host

LIVE = Path(__file__).parent / "fixtures" / "live"


def load(name: str) -> dict:
    return json.loads((LIVE / f"{name}.json").read_text(encoding="utf-8"))


class TestParsers:
    def test_calendar_page_profile_and_upcoming(self):
        data = parse_calendar(load("calendar"))
        assert data["luma_id"].startswith("cal-")
        assert data["kind"] == "calendar"
        assert data["name"]
        assert len(data["events"]) == 1

    def test_profile_page(self):
        data = parse_host(load("profile"))
        assert data["luma_id"].startswith("usr-")
        assert data["kind"] == "user"
        assert data["event_hosted_count"] is not None

    def test_list_entry_is_partial_and_carries_location(self):
        page = load("api_calendar_past_page1")
        event = parse_list_entry(page["entries"][0], "calendar")
        assert event["partial"] is True
        assert event["discovered_via"] == "calendar"
        assert event["luma_id"].startswith("evt-")
        assert event["city"] == "Fixture City"
        assert event["country"] == "IN"
        assert event["calendar_luma_id"].startswith("cal-")
        assert event["hosts"]

    def test_sweep_response_paging_fields(self):
        result = parse_sweep_response(load("api_calendar_past_page1"), "calendar")
        assert len(result["events"]) == 2
        assert result["has_more"] is True
        assert result["next_cursor"] == "cursor-calendar-2"

    def test_sweep_url_uses_cursor_contract(self):
        url = host_sweep_api_url("profile", "usr-1", "past", cursor="abc")
        assert "user/profile/events-hosting" in url
        assert "user_api_id=usr-1" in url
        assert "period=past" in url
        assert "pagination_cursor=abc" in url
        assert "pagination_limit=20" in url


@pytest.mark.django_db
class TestPipelines:
    def _save(self, event):
        from crawler.pipelines import EventPipeline
        return EventPipeline._save_event(event)

    def test_partial_then_detail_merges_and_clears_flag(self):
        partial = parse_list_entry(load("api_calendar_past_page1")["entries"][0], "calendar")
        self._save(partial)
        event = Event.objects.get(luma_id=partial["luma_id"])
        assert event.is_partial is True
        assert event.discovered_via == "calendar"

        detail = dict(partial)
        detail.update(
            partial=False,
            description="Full description",
            categories=["tech"],
            ticket_types=[{"name": "General"}],
            discovered_via="profile",
        )
        self._save(detail)
        event.refresh_from_db()
        assert event.is_partial is False
        assert event.description == "Full description"
        assert event.categories == ["tech"]
        # First-sight provenance is not overwritten.
        assert event.discovered_via == "calendar"

    def test_partial_refresh_does_not_wipe_detail(self):
        partial = parse_list_entry(load("api_calendar_past_page1")["entries"][0], "calendar")
        detail = dict(partial)
        detail.update(partial=False, description="Detailed", categories=["tech"])
        self._save(detail)
        self._save(partial)
        event = Event.objects.get(luma_id=partial["luma_id"])
        assert event.description == "Detailed"
        assert event.categories == ["tech"]

    def test_host_links_are_a_union(self):
        partial = parse_list_entry(load("api_calendar_past_page1")["entries"][0], "calendar")
        self._save(partial)
        second = dict(partial)
        second["hosts"] = partial["hosts"] + [{
            "luma_id": "usr-cohost", "slug": "cohost", "name": "Co Host",
            "kind": "user", "role": "co-host", "raw_json": {},
        }]
        self._save(second)
        event = Event.objects.get(luma_id=partial["luma_id"])
        assert event.event_hosts.count() == 2
        assert EventHost.objects.filter(event=event, host__luma_id="usr-cohost", role="co-host").exists()

    def test_calendar_host_created_and_linked(self):
        partial = parse_list_entry(load("api_calendar_past_page1")["entries"][0], "calendar")
        self._save(partial)
        event = Event.objects.get(luma_id=partial["luma_id"])
        assert event.calendar is not None
        assert event.calendar.kind == Host.KIND_CALENDAR


@pytest.mark.django_db
class TestSpiderRouting:
    def _response(self, url, meta):
        return SimpleNamespace(url=url, meta=meta, headers={"Content-Type": "application/json"})

    def test_calendar_page_starts_both_periods(self):
        spider = LumaSpider()
        results = list(spider._handle_calendar(load("calendar"), "https://luma.com/fixture-slug", 1))
        requests = [r for r in results if hasattr(r, "url")]
        periods = {r.meta.get("sweep_period") for r in requests}
        assert periods == {"future", "past"}
        assert all(r.meta.get("sweep_route") == "calendar" for r in requests)

    def test_profile_page_starts_both_periods(self):
        spider = LumaSpider()
        results = list(spider._handle_host(load("profile"), "https://luma.com/user/fixture-host", 1))
        requests = [r for r in results if hasattr(r, "url")]
        assert {r.meta.get("sweep_period") for r in requests} == {"future", "past"}
        assert all(r.meta.get("sweep_route") == "profile" for r in requests)

    def test_first_page_yields_events_and_cursor_request(self):
        spider = LumaSpider()
        meta = {
            "sweep_route": "calendar", "sweep_api_id": "cal-1",
            "sweep_host_luma_id": "cal-1", "sweep_period": "past",
            "sweep_page": 1, "depth": 1, "source_url": "https://luma.com/cal",
        }
        response = self._response("https://api.luma.com/calendar/get-items?period=past", meta)
        results = list(spider._handle_sweep_api(response, load("api_calendar_past_page1")))
        events = [r for r in results if isinstance(r, EventItem)]
        frontiers = [r for r in results if isinstance(r, FrontierItem)]
        requests = [r for r in results if hasattr(r, "meta")]
        assert len(events) == 2
        assert all(e["partial"] for e in events)
        assert all(e["discovered_via"] == "calendar" for e in events)
        assert any(f["kind"] == "host_profile" for f in frontiers)
        assert any(f["kind"] == "host_calendar" for f in frontiers)
        assert len(requests) == 1
        assert requests[0].meta["sweep_page"] == 2
        assert "pagination_cursor=cursor-calendar-2" in requests[0].url

    def test_list_entry_assigns_creator_and_cohost_roles(self):
        entry = load("api_calendar_past_page1")["entries"][0]
        entry["hosts"][1]["api_id"] = "usr-cohost"
        event = parse_list_entry(entry, "profile")
        roles = {host["luma_id"]: host["role"] for host in event["hosts"]}
        assert roles["usr-fixture-host-host"] == "creator"
        assert roles["usr-cohost"] == "co-host"

    def test_event_page_assigns_creator_and_cohost_roles(self):
        from crawler.parsers.event import parse_event
        data = parse_event(load("event"))
        roles = {host["luma_id"]: host["role"] for host in data["hosts"]}
        assert "creator" in roles.values()
        assert "co-host" in roles.values()

    def test_provenance_is_inferred_from_discovery_parent(self):
        from lumacrawl.models import CrawlTarget

        parent = CrawlTarget.objects.create(
            url="https://luma.com/user/alice", kind=CrawlTarget.KIND_HOST_PROFILE,
        )
        child = CrawlTarget.objects.create(
            url="https://luma.com/evt", kind=CrawlTarget.KIND_EVENT,
            discovered_from=parent,
        )
        spider = LumaSpider()
        assert spider._discovered_via_for_target(child.pk) == "profile"

    def test_manual_submission_provenance(self):
        from lumacrawl.models import CrawlTarget

        target = CrawlTarget.objects.create(
            url="https://luma.com/evt", kind=CrawlTarget.KIND_EVENT,
            source=CrawlTarget.SOURCE_MANUAL, manual_submission_id=5,
        )
        spider = LumaSpider()
        assert spider._discovered_via_for_target(target.pk) == "manual"

    def test_first_page_queues_event_detail_targets(self):
        spider = LumaSpider()
        meta = {
            "sweep_route": "profile", "sweep_api_id": "usr-1",
            "sweep_host_luma_id": "usr-1", "sweep_period": "past",
            "sweep_page": 1, "depth": 1, "source_url": "https://luma.com/user/alice",
        }
        response = self._response("https://api.luma.com/user/profile/events-hosting", meta)
        results = list(spider._handle_sweep_api(response, load("api_profile_past_page1")))
        event_frontiers = [r for r in results if isinstance(r, FrontierItem) and r["kind"] == "event"]
        assert len(event_frontiers) == 2
        assert all(r["requeue"] for r in event_frontiers)

    def test_partial_existing_event_is_requeued_but_full_one_is_not(self):
        from lumacrawl.models import Event

        spider = LumaSpider()
        partial = parse_list_entry(load("api_profile_past_page1")["entries"][0], "profile")
        Event.objects.create(
            luma_id=partial["luma_id"], slug=partial["slug"], url=partial["url"],
            is_partial=True,
        )
        results = list(spider._enqueue_swept_event_detail(partial, "https://luma.com/user/alice", 1))
        assert len(results) == 1 and results[0]["requeue"] is True

        Event.objects.filter(luma_id=partial["luma_id"]).update(is_partial=False)
        assert list(spider._enqueue_swept_event_detail(partial, "https://luma.com/user/alice", 1)) == []

    def test_last_page_does_not_request_more(self):
        spider = LumaSpider()
        meta = {
            "sweep_route": "calendar", "sweep_api_id": "cal-1",
            "sweep_host_luma_id": "cal-1", "sweep_period": "past",
            "sweep_page": 2, "depth": 1, "source_url": "https://luma.com/cal",
        }
        response = self._response("https://api.luma.com/calendar/get-items?period=past", meta)
        results = list(spider._handle_sweep_api(response, load("api_calendar_past_page2")))
        assert not [r for r in results if hasattr(r, "url")]


@pytest.mark.django_db
class TestSweepCompletion:
    def test_clean_profile_sweep_sets_complete(self):
        host = Host.objects.create(luma_id="usr-1", kind=Host.KIND_USER, slug="alice")
        spider = LumaSpider()
        spider._record_sweep_complete("profile", "usr-1", "past")
        host.refresh_from_db()
        assert host.profile_swept_at is not None
        assert host.past_events_complete is True

    def test_personal_calendar_requires_both_routes(self):
        calendar = Host.objects.create(luma_id="cal-1", kind=Host.KIND_CALENDAR)
        host = Host.objects.create(
            luma_id="usr-1", kind=Host.KIND_USER, personal_calendar=calendar,
        )
        spider = LumaSpider()
        spider._record_sweep_complete("profile", "usr-1", "past")
        host.refresh_from_db()
        assert host.past_events_complete is False
        spider._record_sweep_complete("calendar", "cal-1", "past")
        host.refresh_from_db()
        assert host.past_events_complete is True

    def test_failure_clears_flag_and_queues_retry(self):
        from lumacrawl.models import CrawlTarget

        host = Host.objects.create(luma_id="usr-1", kind=Host.KIND_USER, slug="alice")
        target = CrawlTarget.objects.create(
            url="https://luma.com/user/alice", kind=CrawlTarget.KIND_HOST_PROFILE,
            status=CrawlTarget.STATUS_DONE,
        )
        spider = LumaSpider()
        spider._record_sweep_complete("profile", "usr-1", "past")
        host.refresh_from_db()
        assert host.past_events_complete is True

        spider._sweep_failed(SimpleNamespace(meta={
            "sweep_route": "profile", "sweep_host_luma_id": "usr-1",
            "sweep_period": "past", "source_url": "https://luma.com/user/alice",
        }))
        host.refresh_from_db()
        target.refresh_from_db()
        assert host.past_events_complete is False
        assert host.profile_swept_at is None
        assert target.status == CrawlTarget.STATUS_PENDING
        assert target.priority >= 90

        spider._record_sweep_complete("profile", "usr-1", "past")
        host.refresh_from_db()
        assert host.past_events_complete is True
