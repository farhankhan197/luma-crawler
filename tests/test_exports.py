"""AC-001-08: CSV exports contain the expected rows and omit opted-out hosts."""

import csv

import pytest
from django.core.management import call_command

from lumacrawl.models import Event, EventHost, Host


@pytest.mark.django_db
def test_host_export_filters_opted_out_profiles_and_counts_events(tmp_path):
    event = Event.objects.create(luma_id="evt-export", country="IN", name="Fixture event")
    included = Host.objects.create(
        luma_id="usr-export-included", kind="user", slug="sample-host",
        name="Sample Host", social_links={"instagram": "@sample"},
    )
    excluded = Host.objects.create(
        luma_id="usr-export-excluded", kind="user", slug="opted-out",
        name="Opted Out", excluded=True,
    )
    EventHost.objects.create(event=event, host=included)
    EventHost.objects.create(event=event, host=excluded)
    output = tmp_path / "hosts.csv"

    call_command("export_hosts", "--output", str(output))

    with output.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    assert len(rows) == 1
    assert rows[0]["luma_id"] == included.luma_id
    assert rows[0]["luma_url"] == "https://luma.com/user/sample-host"
    assert rows[0]["india_event_count"] == "1"


@pytest.mark.django_db
def test_event_csv_export_has_expected_columns_and_india_rows(tmp_path):
    Event.objects.create(luma_id="evt-india-export", country="IN", name="India Fixture")
    Event.objects.create(luma_id="evt-other-export", country="US", name="Other Fixture")
    output = tmp_path / "events.csv"

    call_command("export_events", "--format", "csv", "--india-only", "--output", str(output))

    with output.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    assert list(rows[0]) == [
        "name", "description", "start_at", "cover_url", "city", "lat", "lng",
        "url", "venue_name", "address", "location_source",
    ]
    assert [row["name"] for row in rows] == ["India Fixture"]
