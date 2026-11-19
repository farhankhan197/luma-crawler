import json
from io import StringIO
import pytest
from django.core.management import call_command
from lumacrawl.models import CrawlTarget, Host, Event, EventHost


@pytest.mark.django_db
def test_backfill_report_summary():
    Host.objects.create(luma_id="usr_comp", kind="user", past_events_complete=True)
    Host.objects.create(luma_id="usr_incomp", kind="user", past_events_complete=False)

    out = StringIO()
    call_command("backfill_report", stdout=out)
    output = out.getvalue()

    assert "Backfill Overview: Total Hosts=" in output
    assert "Complete=1" in output
    assert "Incomplete=1" in output


@pytest.mark.django_db
def test_backfill_report_incomplete_depth_text_and_json():
    h_incomp = Host.objects.create(
        luma_id="usr_deep_1",
        slug="deep-host",
        kind="user",
        past_events_complete=False,
    )
    h_comp = Host.objects.create(
        luma_id="usr_deep_complete",
        slug="finished-host",
        kind="user",
        past_events_complete=True,
    )

    ev = Event.objects.create(
        luma_id="evt_deep_1",
        name="Deep Event",
        url="https://lu.ma/deep1",
        is_backfilled=True,
    )
    EventHost.objects.create(event=ev, host=h_incomp)

    # Crawl target with depth 6 >= 5 for incomplete host
    CrawlTarget.objects.create(
        url="https://api.luma.com/v1/user/events?user_api_id=usr_deep_1",
        kind="profile_history",
        luma_id="usr_deep_1",
        depth=6,
        status="completed",
    )

    # Crawl target with depth 7 for completed host (should be excluded)
    CrawlTarget.objects.create(
        url="https://api.luma.com/v1/user/events?user_api_id=usr_deep_complete",
        kind="profile_history",
        luma_id="usr_deep_complete",
        depth=7,
        status="completed",
    )

    # Crawl target with depth 3 < 5 (should be excluded under default threshold)
    CrawlTarget.objects.create(
        url="https://api.luma.com/v1/user/events?user_api_id=usr_shallow",
        kind="profile_history",
        luma_id="usr_shallow",
        depth=3,
        status="completed",
    )

    # Test text output
    out = StringIO()
    call_command("backfill_report", "--incomplete-depth", stdout=out)
    text = out.getvalue()

    assert "Incomplete Depth Truncation Report" in text
    assert "deep-host" in text
    assert "usr_deep_1" in text
    assert "finished-host" not in text
    assert "usr_shallow" not in text

    # Test JSON output
    out_json = StringIO()
    call_command("backfill_report", "--incomplete-depth", "--json", stdout=out_json)
    data = json.loads(out_json.getvalue())

    assert len(data) == 1
    row = data[0]
    assert row["slug"] == "deep-host"
    assert row["api_id"] == "usr_deep_1"
    assert row["reached_depth"] == 6
    assert row["events_found"] == 1
    assert "Depth limit hit" in row["truncation_reason"]


@pytest.mark.django_db
def test_backfill_report_custom_depth_threshold():
    Host.objects.create(
        luma_id="usr_thresh_3",
        slug="shallow-host",
        kind="user",
        past_events_complete=False,
    )
    CrawlTarget.objects.create(
        url="https://api.luma.com/v1/user/events?user_api_id=usr_thresh_3",
        kind="profile_history",
        luma_id="usr_thresh_3",
        depth=3,
        status="completed",
    )

    out_json = StringIO()
    call_command(
        "backfill_report",
        "--incomplete-depth",
        "--depth-threshold",
        "3",
        "--json",
        stdout=out_json,
    )
    data = json.loads(out_json.getvalue())
    assert len(data) == 1
    assert data[0]["api_id"] == "usr_thresh_3"
