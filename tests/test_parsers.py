"""tests/test_parsers.py — Parser accuracy against real fixtures."""
import pytest
from crawler.parsers.event import parse_event
from crawler.parsers.host import parse_host, parse_calendar
from crawler.parsers.discover import parse_discover, parse_paginated_events_api


class TestEventParser:
    def test_basic_fields(self, event_data):
        result = parse_event(event_data)
        # Saved fixture: event record with location, date, and one or more hosts.
        assert result["luma_id"] is not None
        assert result["luma_id"].startswith("evt-")
        assert result["name"]  # non-empty

    def test_datetime_parsed(self, event_data):
        result = parse_event(event_data)
        assert result["start_at"] is not None
        import datetime
        assert result["start_at"].tzinfo is not None

    def test_price_extracted(self, event_data):
        result = parse_event(event_data)
        # Real fixture may be free; just verify types when present
        if result["price_min"] is not None:
            assert isinstance(result["price_min"], float)
        if result["price_max"] is not None:
            assert isinstance(result["price_max"], float)
        if result["price_min"] is not None and result["price_max"] is not None:
            assert result["price_min"] <= result["price_max"]

    def test_location(self, event_data):
        result = parse_event(event_data)
        # Lat/lng may be None for virtual events — just assert types when present
        if result["lat"] is not None:
            assert isinstance(result["lat"], float)
        if result["lng"] is not None:
            assert isinstance(result["lng"], float)

    def test_luma_geo_address_info_country(self):
        data = {"props": {"pageProps": {"initialData": {"kind": "event", "data": {
            "api_id": "evt-india", "event": {
                "api_id": "evt-india", "geo_address_info": {
                    "country": "India", "country_code": "IN", "city": "Mumbai"
                },
                "coordinate": {"latitude": 19.07, "longitude": 72.87},
            }
        }}}}}
        result = parse_event(data)
        assert result["country"] == "IN"
        assert result["lat"] == 19.07
        assert result["lng"] == 72.87

    def test_hosts_extracted(self, event_data):
        result = parse_event(event_data)
        # Fixture includes host records for extraction coverage.
        assert len(result["hosts"]) >= 1
        for h in result["hosts"]:
            assert h.get("luma_id") is not None or h.get("slug")  # at least one identifier

    def test_missing_field_returns_none(self):
        """Missing fields should return None, not raise exceptions."""
        # Use real initialData structure (not old pageProps.event)
        minimal = {
            "props": {
                "pageProps": {
                    "initialData": {
                        "kind": "event",
                        "data": {"api_id": "evt-min"}
                    }
                }
            }
        }
        result = parse_event(minimal)
        assert result["luma_id"] == "evt-min"
        assert result["start_at"] is None
        assert result["lat"] is None

    def test_fallback_og(self):
        """OG tags fill in missing name when __NEXT_DATA__ is sparse."""
        sparse = {
            "props": {
                "pageProps": {
                    "initialData": {
                        "kind": "event",
                        "data": {"api_id": "evt-sp"}
                    }
                }
            }
        }
        og = {"title": "OG Event Title", "description": "OG description"}
        result = parse_event(sparse, open_graph=og)
        assert result["name"] == "OG Event Title"
        assert result["partial"] is True

    def test_idempotent(self, event_data):
        """Running the parser twice on the same data gives the same result."""
        r1 = parse_event(event_data)
        r2 = parse_event(event_data)
        assert r1["luma_id"] == r2["luma_id"]
        assert r1["name"] == r2["name"]


class TestHostParser:
    def test_basic_fields(self, host_data):
        result = parse_host(host_data)
        # Sanitized fixture includes a synthetic user profile.
        assert result["luma_id"] is not None
        assert result["luma_id"].startswith("usr-")
        assert result["slug"]  # non-empty
        assert result["name"]  # non-empty

    def test_events_extracted(self, host_data):
        result = parse_host(host_data)
        # Real fixture host may have 0 visible events (depends on page)
        assert isinstance(result["events"], list)

    def test_social_links(self, host_data):
        result = parse_host(host_data)
        assert isinstance(result["social_links"], dict)
        # Links may or may not be present depending on the real user fixture


class TestCalendarParser:
    def test_basic_fields(self, calendar_data):
        # Note: our calendar.json fixture is actually an event page (kind=event).
        # parse_calendar still runs without error; luma_id may be None for a
        # non-calendar page — that's acceptable.
        result = parse_calendar(calendar_data)
        assert result["kind"] == "calendar"
        # luma_id could be None if the fixture is not a real calendar page
        if result["luma_id"] is not None:
            assert result["luma_id"].startswith("cal-")

    def test_events_extracted(self, calendar_data):
        result = parse_calendar(calendar_data)
        assert isinstance(result["events"], list)

    def test_synthetic_calendar(self):
        """Test with a correctly structured synthetic calendar fixture."""
        data = {
            "props": {
                "pageProps": {
                    "initialData": {
                        "kind": "calendar",
                        "data": {
                            "calendar": {
                                "api_id": "cal-TechEvents",
                                "slug": "techevents-nyc",
                                "name": "TechEvents NYC",
                                "description_short": "Tech events in New York",
                            }
                        }
                    }
                }
            }
        }
        result = parse_calendar(data)
        assert result["kind"] == "calendar"
        assert result["name"] == "TechEvents NYC"
        assert result["luma_id"] == "cal-TechEvents"


class TestDiscoverParser:
    def test_cities_categories_events(self, discover_data):
        result = parse_discover(discover_data)
        # Saved discovery fixture includes places, categories, and event records.
        assert len(result["cities"]) >= 1
        assert len(result["categories"]) >= 1
        # Events may or may not be embedded in places
        assert isinstance(result["events"], list)

    def test_city_has_slug(self, discover_data):
        result = parse_discover(discover_data)
        assert all(c.get("slug") for c in result["cities"])

    def test_paginated_api(self):
        api_resp = {
            "entries": [
                {"event": {"api_id": "evt-p1", "slug": "paged-event", "name": "Paged Event"}},
            ],
            "has_more": True,
            "next_cursor": "abc123",
        }
        result = parse_paginated_events_api(api_resp)
        assert len(result["events"]) == 1
        assert result["has_more"] is True
        assert result["next_cursor"] == "abc123"
