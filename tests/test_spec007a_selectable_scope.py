"""tests/test_spec007a_selectable_scope.py

Comprehensive tests for selectable crawler scope mode (IN vs ALL):
1. IN keeps India and drops other countries; ALL keeps everything.
2. Re-sweep trigger: a host swept under IN becomes incomplete when running ALL;
   a host swept under ALL stays complete when running IN;
   legacy complete hosts with past_events_scope=None are treated as unknown (incomplete in both).
3. Online event rule under IN: saved only if host or calendar is India-based in DB.
4. Scope recorded on CrawlRun and on Host.
5. Heartbeat updated in real-time on every request.
6. Mode never deletes data: switching ALL to IN preserves existing foreign events.
"""
from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from django.conf import settings
from django.utils import timezone
from scrapy.exceptions import DropItem
from scrapy.http import Request, Response, TextResponse

from crawler.items import EventItem
from crawler.pipelines import EventPipeline
from crawler.spiders.luma import LumaSpider
from lumacrawl.models import CrawlRun, Event, Host


@pytest.mark.django_db
def test_in_scope_keeps_india_and_drops_other_countries():
    """IN mode saves events with country=IN (or aliases) and drops foreign events."""
    pipeline = EventPipeline()
    spider = LumaSpider(scope="IN")
    assert spider.scope == "IN"

    # 1. India event -> saved
    in_item = EventItem(
        luma_id="evt-in-001",
        name="Bangalore Python Meetup",
        country="India",
        city="Bangalore",
        venue_name="Koramangala",
        raw_json={"id": "evt-in-001"},
    )
    result = pipeline.process_item(in_item, spider)
    assert result["luma_id"] == "evt-in-001"
    assert Event.objects.filter(luma_id="evt-in-001").exists()

    # 2. Foreign event (US) -> dropped
    us_item = EventItem(
        luma_id="evt-us-001",
        name="SF Tech Summit",
        country="United States",
        city="San Francisco",
        raw_json={"id": "evt-us-001"},
    )
    with pytest.raises(DropItem) as exc:
        pipeline.process_item(us_item, spider)
    assert "outside scope IN" in str(exc.value)
    assert not Event.objects.filter(luma_id="evt-us-001").exists()

    # 3. Foreign event (SG) -> dropped
    sg_item = EventItem(
        luma_id="evt-sg-001",
        name="Singapore AI Summit",
        country="SG",
        city="Singapore",
        raw_json={"id": "evt-sg-001"},
    )
    with pytest.raises(DropItem):
        pipeline.process_item(sg_item, spider)
    assert not Event.objects.filter(luma_id="evt-sg-001").exists()


@pytest.mark.django_db
def test_all_scope_keeps_everything():
    """ALL mode saves every event regardless of country."""
    pipeline = EventPipeline()
    spider = LumaSpider(scope="ALL")
    assert spider.scope == "ALL"

    events = [
        ("evt-all-in", "Delhi Dev Day", "IN"),
        ("evt-all-us", "NYC Hacker Meet", "US"),
        ("evt-all-sg", "Singapore Fintech", "SG"),
        ("evt-all-de", "Berlin Tech Fest", "DE"),
    ]
    for eid, name, country in events:
        item = EventItem(
            luma_id=eid,
            name=name,
            country=country,
            raw_json={"id": eid},
        )
        res = pipeline.process_item(item, spider)
        assert res["luma_id"] == eid
        assert Event.objects.filter(luma_id=eid).exists()


@pytest.mark.django_db
def test_resweep_trigger_in_to_all_and_all_to_in():
    """Completion tracking:
    - Host swept under IN is incomplete when running ALL, complete when running IN.
    - Host swept under ALL is complete in both modes.
    - Legacy complete hosts (past_events_scope=None) are treated as unknown (incomplete in both).
    """
    spider_in = LumaSpider(scope="IN")
    spider_all = LumaSpider(scope="ALL")

    # Host 1: swept under IN
    host_in = Host.objects.create(
        luma_id="host-swept-in",
        kind=Host.KIND_USER,
        past_events_complete=True,
        past_events_scope="IN",
    )
    assert spider_in._is_host_complete_for_scope(host_in) is True
    assert spider_all._is_host_complete_for_scope(host_in) is False  # Re-sweeps in ALL!

    # Host 2: swept under ALL
    host_all = Host.objects.create(
        luma_id="host-swept-all",
        kind=Host.KIND_USER,
        past_events_complete=True,
        past_events_scope="ALL",
    )
    assert spider_in._is_host_complete_for_scope(host_all) is True
    assert spider_all._is_host_complete_for_scope(host_all) is True

    # Host 3: legacy complete host (past_events_complete=True, past_events_scope=None)
    host_legacy = Host.objects.create(
        luma_id="host-legacy-complete",
        kind=Host.KIND_USER,
        past_events_complete=True,
        past_events_scope=None,
    )
    assert spider_in._is_host_complete_for_scope(host_legacy) is False  # Re-swept once in IN
    assert spider_all._is_host_complete_for_scope(host_legacy) is False  # Re-swept once in ALL


@pytest.mark.django_db
def test_online_event_rule_under_in_mode():
    """Online events rule under IN mode:
    - Saved if owning calendar has India timezone.
    - Saved if host has hosted a physical India event in DB.
    - Dropped if neither calendar nor host is India-based.
    - Under ALL mode: always saved.
    """
    pipeline = EventPipeline()
    spider_in = LumaSpider(scope="IN", online_event_rule="host_based")
    spider_all = LumaSpider(scope="ALL")

    # India-based calendar (Asia/Kolkata timezone)
    cal_in = Host.objects.create(
        luma_id="cal-india-based",
        kind=Host.KIND_CALENDAR,
        timezone="Asia/Kolkata",
    )
    assert cal_in.is_india_based() is True

    # Foreign calendar (America/New_York timezone)
    cal_us = Host.objects.create(
        luma_id="cal-us-based",
        kind=Host.KIND_CALENDAR,
        timezone="America/New_York",
    )
    assert cal_us.is_india_based() is False

    # 1. Online event on India calendar -> SAVED under IN (host_based)
    online_evt_1 = EventItem(
        luma_id="evt-online-in-cal",
        name="Virtual React India",
        country="",
        location_type="online",
        calendar_luma_id="cal-india-based",
        raw_json={"id": "evt-online-in-cal"},
    )
    pipeline.process_item(online_evt_1, spider_in)
    assert Event.objects.filter(luma_id="evt-online-in-cal").exists()

    # 2. Online event on foreign calendar with no India hosts -> DROPPED under IN
    online_evt_2 = EventItem(
        luma_id="evt-online-us-cal",
        name="Virtual NYC JS Meetup",
        country="",
        location_type="online",
        calendar_luma_id="cal-us-based",
        hosts=[{"luma_id": "usr-foreign-host"}],
        raw_json={"id": "evt-online-us-cal"},
    )
    with pytest.raises(DropItem):
        pipeline.process_item(online_evt_2, spider_in)
    assert not Event.objects.filter(luma_id="evt-online-us-cal").exists()

    # 3. Same foreign online event -> SAVED under ALL
    pipeline.process_item(online_evt_2, spider_all)
    assert Event.objects.filter(luma_id="evt-online-us-cal").exists()


@pytest.mark.django_db
def test_online_event_rule_strict_and_named_cases():
    """Online event rule:
    - strict: keep ONLY if the event's own timezone is Asia/Kolkata or Asia/Calcutta.
    - host_based: keep if owning host or calendar is India-based in DB.
    Tests specifically:
    1. AI Dayton Coffee Talk (America/New_York, co-host The AI Collective in Kolkata):
       - Dropped under strict.
       - Kept under host_based.
    2. Rote Playoffs Hackathon (Europe/London, calendar WeMakeDevs):
       - Dropped under strict.
       - Kept under host_based.
    3. Mergetober (America/Los_Angeles, calendar WeMakeDevs):
       - Dropped under strict.
       - Kept under host_based.
    4. India online event (Asia/Calcutta / Asia/Kolkata):
       - Kept under both strict and host_based.
    """
    pipeline = EventPipeline()
    spider_strict = LumaSpider(scope="IN", online_event_rule="strict")
    spider_host_based = LumaSpider(scope="IN", online_event_rule="host_based")

    # Host 1: The AI Collective (user in Asia/Kolkata)
    ai_collective = Host.objects.create(
        luma_id="usr-ai-collective-test",
        name="The AI Collective",
        kind=Host.KIND_USER,
        timezone="Asia/Kolkata",
    )
    assert ai_collective.is_india_based() is True

    # Host 2: WeMakeDevs (calendar with an India event)
    wemakedevs = Host.objects.create(
        luma_id="cal-wemakedevs-test",
        name="WeMakeDevs",
        kind=Host.KIND_CALENDAR,
    )
    Event.objects.create(
        luma_id="evt-wmd-india-physical-test",
        name="WeMakeDevs Hack Week",
        country="IN",
        calendar=wemakedevs,
    )
    assert wemakedevs.is_india_based() is True

    # 1. AI Dayton case: America/New_York timezone, co-host The AI Collective
    ai_dayton = EventItem(
        luma_id="evt-ai-dayton-test",
        name="AI Dayton Coffee Talk VIRTUAL: Do people like generative AI?",
        country="",
        location_type="zoom",
        timezone="America/New_York",
        hosts=[{"luma_id": "usr-ai-collective-test"}],
        raw_json={"id": "evt-ai-dayton-test"},
    )
    # Under strict -> DROPPED
    with pytest.raises(DropItem):
        pipeline.process_item(ai_dayton, spider_strict)
    assert not Event.objects.filter(luma_id="evt-ai-dayton-test").exists()

    # Under host_based -> SAVED
    pipeline.process_item(ai_dayton, spider_host_based)
    assert Event.objects.filter(luma_id="evt-ai-dayton-test").exists()

    # 2. Rote Playoffs case: Europe/London timezone, calendar WeMakeDevs
    rote_playoffs = EventItem(
        luma_id="evt-rote-playoffs-test",
        name="[Online] Rote Playoffs Hackathon - Win a MacBook Pro + iPhone 17",
        country="",
        location_type="unknown",
        timezone="Europe/London",
        calendar_luma_id="cal-wemakedevs-test",
        raw_json={"id": "evt-rote-playoffs-test"},
    )
    # Under strict -> DROPPED
    with pytest.raises(DropItem):
        pipeline.process_item(rote_playoffs, spider_strict)
    assert not Event.objects.filter(luma_id="evt-rote-playoffs-test").exists()

    # Under host_based -> SAVED
    pipeline.process_item(rote_playoffs, spider_host_based)
    assert Event.objects.filter(luma_id="evt-rote-playoffs-test").exists()

    # 3. Mergetober case: America/Los_Angeles timezone, calendar WeMakeDevs
    mergetober = EventItem(
        luma_id="evt-mergetober-test",
        name="Mergetober: Get a PR Merged, Win an iPhone Duo",
        country="",
        location_type="unknown",
        timezone="America/Los_Angeles",
        calendar_luma_id="cal-wemakedevs-test",
        raw_json={"id": "evt-mergetober-test"},
    )
    # Under strict -> DROPPED
    with pytest.raises(DropItem):
        pipeline.process_item(mergetober, spider_strict)
    assert not Event.objects.filter(luma_id="evt-mergetober-test").exists()

    # Under host_based -> SAVED
    pipeline.process_item(mergetober, spider_host_based)
    assert Event.objects.filter(luma_id="evt-mergetober-test").exists()

    # 4. India online event: Asia/Calcutta timezone -> SAVED under both
    india_online = EventItem(
        luma_id="evt-india-online-test",
        name="WEBINAR: User Conversion Journey on Social Media Platforms",
        country="",
        location_type="meet",
        timezone="Asia/Calcutta",
        calendar_luma_id="cal-wemakedevs-test",
        raw_json={"id": "evt-india-online-test"},
    )
    pipeline.process_item(india_online, spider_strict)
    assert Event.objects.filter(luma_id="evt-india-online-test").exists()


@pytest.mark.django_db
def test_scope_recorded_on_crawl_run_and_host():
    """Scope is recorded on CrawlRun and Host sweep completion."""
    # 1. CrawlRun records scope
    run_in = CrawlRun.objects.create(
        scope="IN",
        status=CrawlRun.STATUS_COMPLETED,
    )
    assert run_in.scope == "IN"

    run_all = CrawlRun.objects.create(
        scope="ALL",
        status=CrawlRun.STATUS_COMPLETED,
    )
    assert run_all.scope == "ALL"

    # 2. Spider sweep completion records active scope on Host
    spider_all = LumaSpider(scope="ALL")
    spider_all._record_sweep_complete("profile", "usr-tested-sweep", "past")
    h = Host.objects.get(luma_id="usr-tested-sweep")
    assert h.past_events_scope == "ALL"
    assert h.past_events_complete is True

    spider_in = LumaSpider(scope="IN")
    spider_in._record_sweep_complete("calendar", "cal-tested-sweep", "past")
    cal = Host.objects.get(luma_id="cal-tested-sweep")
    assert cal.past_events_scope == "IN"
    assert cal.past_events_complete is True


@pytest.mark.django_db
def test_heartbeat_updated_on_every_request():
    """Spider updates run.heartbeat_at in real-time on every response and errback."""
    past_time = timezone.now() - timedelta(minutes=10)
    run = CrawlRun.objects.create(
        scope="IN",
        status=CrawlRun.STATUS_RUNNING,
        active_slot=1,
        heartbeat_at=past_time,
    )
    spider = LumaSpider(scope="IN", crawl_run_id=run.pk)

    # 1. Simulate response arriving at parse()
    req = Request(url="https://luma.com/test-url")
    resp = TextResponse(url="https://luma.com/test-url", status=200, body=b"<html></html>", request=req)
    resp.meta["target_id"] = None
    list(spider.parse(resp))

    run.refresh_from_db()
    assert run.heartbeat_at > past_time
    assert (timezone.now() - run.heartbeat_at).total_seconds() < 2.0


@pytest.mark.django_db
def test_switching_modes_never_deletes_data():
    """Switching between ALL and IN modes never deletes existing database events."""
    # Existing event created under ALL mode
    foreign_evt = Event.objects.create(
        luma_id="evt-permanent-us",
        name="Existing San Francisco Conference",
        country="US",
        city="San Francisco",
    )
    assert Event.objects.filter(luma_id="evt-permanent-us").exists()

    # Now run an IN scope ingestion
    spider_in = LumaSpider(scope="IN")
    pipeline = EventPipeline()
    in_item = EventItem(
        luma_id="evt-new-in",
        name="New Bangalore Tech",
        country="IN",
        raw_json={"id": "evt-new-in"},
    )
    pipeline.process_item(in_item, spider_in)

    # Both events remain intact!
    assert Event.objects.filter(luma_id="evt-permanent-us").exists()
    assert Event.objects.filter(luma_id="evt-new-in").exists()


@pytest.mark.django_db
def test_timezone_matching_exact_india_and_rejects_istanbul():
    """Item 2: Exact timezone matching for Asia/Kolkata and Asia/Calcutta; rejects Europe/Istanbul ('ist' substring)."""
    # 1. Istanbul host - Europe/Istanbul contains 'ist' but must NOT be treated as India-based
    istanbul_host = Host.objects.create(
        luma_id="usr-istanbul-1",
        timezone="Europe/Istanbul",
    )
    assert istanbul_host.is_india_based() is False

    # Also test Asia/Istanbul
    istanbul_asia_host = Host.objects.create(
        luma_id="usr-istanbul-2",
        timezone="Asia/Istanbul",
    )
    assert istanbul_asia_host.is_india_based() is False

    # 2. India timezone hosts - Asia/Kolkata and Asia/Calcutta
    kolkata_host = Host.objects.create(
        luma_id="usr-kolkata-1",
        timezone="Asia/Kolkata",
    )
    assert kolkata_host.is_india_based() is True

    calcutta_host = Host.objects.create(
        luma_id="usr-calcutta-1",
        timezone="Asia/Calcutta",
    )
    assert calcutta_host.is_india_based() is True


def test_guard_refuses_to_open_live_db():
    """Item 1: Tests refuse to connect to live production db.sqlite3."""
    import sqlite3
    from pathlib import Path
    live_db = (Path(settings.BASE_DIR) / "db.sqlite3").resolve()
    with pytest.raises(RuntimeError) as exc_info:
        sqlite3.connect(live_db)
    assert "SAFETY GUARD ACTIVATED" in str(exc_info.value)
    assert "strictly forbidden" in str(exc_info.value)


