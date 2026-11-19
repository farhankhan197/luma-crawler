"""Tests for Spec 007A: Purge host semantics, tombstone field clearance, and raw_json scrubbing (REQ-007A-09, AC-007A-07)."""

import json

import pytest
from django.core.management import call_command
from django.utils import timezone

from crawler.items import FrontierItem, HostItem
from crawler.pipelines import FrontierPipeline, HostPipeline
from lumacrawl.models import CrawlTarget, Event, EventHost, EventSnapshot, Host


@pytest.mark.django_db
def test_purge_host_tombstone_clears_all_non_tombstone_fields():
    """Implementation Note: Assert every single non-tombstone field on Host is empty/null/false."""
    calendar_owner = Host.objects.create(luma_id="cal-personal-parent", kind=Host.KIND_CALENDAR)

    host = Host.objects.create(
        luma_id="usr-to-purge-100",
        kind=Host.KIND_USER,
        slug="john_doe_organizer",
        name="Johnathan Doe",
        bio="Organizing AI meetups in Mumbai.",
        avatar_url="https://images.lumacdn.com/avatars/johndoe.jpg",
        website="https://johndoe.org",
        social_links={"instagram": "https://instagram.com/johndoe_ai", "twitter": "https://x.com/johndoe"},
        timezone="Asia/Kolkata",
        is_verified=True,
        joined_at=timezone.now(),
        event_hosted_count=25,
        event_attended_count=150,
        event_together_count=10,
        raw_json={"user": {"api_id": "usr-to-purge-100", "secret": "internal_val"}},
        personal_calendar=calendar_owner,
        cover_image_permission=Host.COVER_PERMISSION_GRANTED,
        first_seen_at=timezone.now(),
        last_crawled_at=timezone.now(),
        profile_swept_at=timezone.now(),
        calendar_swept_at=timezone.now(),
        past_events_complete=True,
        yield_score=0.88,
    )

    # Execute purge_host command
    call_command("purge_host", "john_doe_organizer")
    host.refresh_from_db()

    # 1. Tombstone status: luma_id is strictly kept, excluded and opted_out set to True
    assert host.luma_id == "usr-to-purge-100"
    assert host.excluded is True
    assert host.opted_out is True
    assert host.opted_out_at is not None
    assert "Purged by purge_host" in host.opt_out_reason

    # 2. Every single other field on Host is cleared
    assert host.slug == ""
    assert host.name == ""
    assert host.bio == ""
    assert host.avatar_url == ""
    assert host.website == ""
    assert host.social_links == {}
    assert host.timezone == ""
    assert host.is_verified is None
    assert host.joined_at is None
    assert host.event_hosted_count is None
    assert host.event_attended_count is None
    assert host.event_together_count is None
    assert host.raw_json == {}
    assert host.personal_calendar is None
    assert host.cover_image_permission == Host.COVER_PERMISSION_NONE
    assert host.first_seen_at is None
    assert host.last_crawled_at is None
    assert host.profile_swept_at is None
    assert host.calendar_swept_at is None
    assert host.past_events_complete is False
    assert host.yield_score == 0.0


@pytest.mark.django_db
def test_purge_host_event_preservation_and_scrubbing():
    """AC-007A-07: Delete orphaned events, preserve calendar/co-hosted events, and scrub raw_json across events & snapshots."""
    purged_luma_id = "usr-purge-target-200"
    purged_username = "alice_dev"
    purged_name = "Alice Wonder"

    purged_host = Host.objects.create(
        luma_id=purged_luma_id,
        kind=Host.KIND_USER,
        slug=purged_username,
        name=purged_name,
    )
    co_host = Host.objects.create(
        luma_id="usr-cohost-stay-300",
        kind=Host.KIND_USER,
        slug="bob_cohost",
        name="Bob Builder",
    )
    calendar = Host.objects.create(
        luma_id="cal-community-400",
        kind=Host.KIND_CALENDAR,
        slug="tech_community",
        name="Tech Community Bangalore",
    )

    # 1. Event 1: Solo event by purged host (no calendar, no co-host) -> Should be DELETED
    evt1 = Event.objects.create(
        luma_id="evt-solo-orphan-1",
        name="Solo Orphan Event",
        raw_json={"user_api_id": purged_luma_id, "name": "Solo Orphan Event"},
    )
    EventHost.objects.create(event=evt1, host=purged_host, role="host")

    # 2. Event 2: Calendar-attached event -> Should be KEPT and SCRUBBED
    evt2_payload = {
        "user_api_id": purged_luma_id,
        "name": "Community Tech Gathering",
        "hosts": [
            {"api_id": purged_luma_id, "username": purged_username, "name": purged_name, "role": "host"},
        ],
        "calendar": {"api_id": "cal-community-400", "name": "Tech Community Bangalore"},
    }
    evt2 = Event.objects.create(
        luma_id="evt-calendar-attached-2",
        name="Community Tech Gathering",
        calendar=calendar,
        raw_json=evt2_payload,
    )
    EventHost.objects.create(event=evt2, host=purged_host, role="host")
    snap2 = EventSnapshot.objects.create(
        event=evt2,
        content_hash="hash2",
        raw_json=evt2_payload,
    )

    # 3. Event 3: Co-hosted event -> Should be KEPT and SCRUBBED
    evt3_payload = {
        "user_api_id": purged_luma_id,
        "name": "Joint Hackathon 2026",
        "hosts": [
            {"api_id": purged_luma_id, "username": purged_username, "name": purged_name, "role": "host"},
            {"api_id": "usr-cohost-stay-300", "username": "bob_cohost", "name": "Bob Builder", "role": "co-host"},
        ],
    }
    evt3 = Event.objects.create(
        luma_id="evt-cohosted-3",
        name="Joint Hackathon 2026",
        raw_json=evt3_payload,
    )
    EventHost.objects.create(event=evt3, host=purged_host, role="host")
    EventHost.objects.create(event=evt3, host=co_host, role="co-host")
    snap3 = EventSnapshot.objects.create(
        event=evt3,
        content_hash="hash3",
        raw_json=evt3_payload,
    )

    # Execute purge_host
    call_command("purge_host", purged_username)

    # Assert 1: Solo event is deleted
    assert not Event.objects.filter(luma_id="evt-solo-orphan-1").exists()

    # Assert 2: Calendar event and co-hosted event are preserved
    assert Event.objects.filter(luma_id="evt-calendar-attached-2").exists()
    assert Event.objects.filter(luma_id="evt-cohosted-3").exists()

    # Assert 3: Purged host's EventHost links are deleted
    assert not EventHost.objects.filter(host=purged_host).exists()
    # But Bob's co-host link on Event 3 is preserved!
    assert EventHost.objects.filter(event=evt3, host=co_host).exists()

    # Assert 4: Scrubbing assertion — full substring search across stored raw_json yields 0 occurrences
    evt2.refresh_from_db()
    evt3.refresh_from_db()
    snap2.refresh_from_db()
    snap3.refresh_from_db()

    for payload_obj in (evt2.raw_json, evt3.raw_json, snap2.raw_json, snap3.raw_json):
        raw_str = json.dumps(payload_obj)
        assert purged_luma_id not in raw_str
        assert purged_username not in raw_str
        assert purged_name not in raw_str

    # Assert 5: Bob is still intact in Event 3's hosts list
    assert "usr-cohost-stay-300" in json.dumps(evt3.raw_json)
    assert "Bob Builder" in json.dumps(evt3.raw_json)


@pytest.mark.django_db
def test_tombstone_blocks_snowball_recollection():
    """AC-007A-07: Snowball crawling never re-adds or re-populates a tombstoned host."""
    tombstone = Host.objects.create(
        luma_id="usr-tombstone-recollect",
        kind=Host.KIND_USER,
        excluded=True,
        opted_out=True,
    )

    # 1. Pipeline drops FrontierItem for tombstone
    fp = FrontierPipeline()
    fp.process_item(
        FrontierItem(
            url="https://api.luma.com/user/profile/events-hosting?user_api_id=usr-tombstone-recollect&period=past",
            kind=CrawlTarget.KIND_PROFILE_HISTORY,
            luma_id="usr-tombstone-recollect",
            priority=-10,
        ),
        None,
    )
    assert not CrawlTarget.objects.filter(luma_id="usr-tombstone-recollect").exists()

    # 2. HostPipeline preserves tombstone and does not re-populate name/bio/slug
    hp = HostPipeline()
    hp.process_item(
        HostItem(
            luma_id="usr-tombstone-recollect",
            kind="user",
            slug="attacker_repopulate",
            name="Should Never Be Saved",
            bio="Malicious re-population",
            raw_json={},
        ),
        None,
    )
    tombstone.refresh_from_db()
    assert tombstone.name == ""
    assert tombstone.slug == ""
    assert tombstone.bio == ""
    assert tombstone.excluded is True
