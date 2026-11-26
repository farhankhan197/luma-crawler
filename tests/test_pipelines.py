"""tests/test_pipelines.py — Pipeline idempotency tests."""
import pytest
from lumacrawl.models import Event, Host, EventSnapshot


@pytest.mark.django_db
class TestEventPipeline:
    def _save_event(self, data):
        from crawler.pipelines import EventPipeline
        return EventPipeline._save_event(data)

    def _make_event_data(self, luma_id="evt-test1"):
        return {
            "luma_id": luma_id,
            "slug": "test-event",
            "url": "https://luma.com/test-event",
            "name": "Test Event",
            "description": "A test.",
            "start_at": None,
            "end_at": None,
            "timezone": "UTC",
            "cover_url": "",
            "visibility": "public",
            "location_type": "offline",
            "venue_name": "Test Venue",
            "address": "123 Test St",
            "city": "New York",
            "region": "NY",
            "country": "US",
            "lat": 40.7, "lng": -74.0,
            "is_free": False,
            "price_min": 50.0, "price_max": 100.0,
            "currency": "USD",
            "ticket_types": [],
            "capacity": 100,
            "is_sold_out": False,
            "requires_approval": False,
            "categories": ["tech"],
            "tags": ["ai"],
            "calendar_luma_id": None,
            "hosts": [],
            "raw_json": {"api_id": luma_id, "name": "Test Event"},
            "partial": False,
        }

    def test_creates_event(self):
        data = self._make_event_data()
        self._save_event(data)
        assert Event.objects.filter(luma_id="evt-test1").exists()

    def test_idempotent_double_run(self):
        """Running pipeline on same data twice creates no duplicates."""
        data = self._make_event_data()
        self._save_event(data)
        self._save_event(data)
        assert Event.objects.filter(luma_id="evt-test1").count() == 1

    def test_snapshot_on_first_save(self):
        data = self._make_event_data()
        self._save_event(data)
        event = Event.objects.get(luma_id="evt-test1")
        assert event.snapshots.count() == 1

    def test_no_new_snapshot_when_unchanged(self):
        """No new snapshot if content_hash didn't change."""
        data = self._make_event_data()
        self._save_event(data)
        self._save_event(data)
        event = Event.objects.get(luma_id="evt-test1")
        assert event.snapshots.count() == 1

    def test_snapshot_on_change(self):
        """New snapshot written when content changes."""
        data = self._make_event_data()
        self._save_event(data)

        data2 = dict(data)
        data2["name"] = "Updated Event Name"
        data2["raw_json"] = {"api_id": "evt-test1", "name": "Updated Event Name"}
        self._save_event(data2)

        event = Event.objects.get(luma_id="evt-test1")
        assert event.snapshots.count() == 2

    def test_host_link_created(self):
        data = self._make_event_data()
        data["hosts"] = [{
            "luma_id": "usr-h1",
            "slug": "alice",
            "name": "Alice",
            "avatar_url": "",
            "role": "creator",
            "kind": "user",
            "raw_json": {},
        }]
        self._save_event(data)
        event = Event.objects.get(luma_id="evt-test1")
        assert event.event_hosts.filter(host__luma_id="usr-h1").exists()


@pytest.mark.django_db
class TestHostPipeline:
    def _save_host(self, data):
        from crawler.pipelines import HostPipeline
        return HostPipeline._save_host(data)

    def test_creates_host(self):
        self._save_host({"luma_id": "usr-h1", "kind": "user", "slug": "alice", "name": "Alice", "bio": "", "avatar_url": "", "website": "", "social_links": {}, "raw_json": {}})
        assert Host.objects.filter(luma_id="usr-h1").exists()

    def test_idempotent(self):
        data = {"luma_id": "usr-h2", "kind": "user", "slug": "bob", "name": "Bob", "bio": "", "avatar_url": "", "website": "", "social_links": {}, "raw_json": {}}
        self._save_host(data)
        self._save_host(data)
        assert Host.objects.filter(luma_id="usr-h2").count() == 1

    def test_truncates_overlong_scraped_strings(self):
        from crawler.items import EventItem, HostItem
        from crawler.pipelines import EventPipeline, HostPipeline
        from types import SimpleNamespace

        spider = SimpleNamespace(scope="ALL", online_event_rule="strict")
        h_item = HostItem(luma_id="usr-long", kind="user", slug="s" * 400, name="N" * 700, raw_json={})
        HostPipeline().process_item(h_item, spider)
        host = Host.objects.get(luma_id="usr-long")
        assert len(host.slug) == 255
        assert len(host.name) == 500

        e_item = EventItem(
            luma_id="evt-long",
            name="E" * 1500,
            slug="sl" * 300,
            city="C" * 400,
            url="https://lu.ma/evt-long",
            country="IN",
            raw_json={"id": "evt-long"},
        )
        EventPipeline().process_item(e_item, spider)
        ev = Event.objects.get(luma_id="evt-long")
        assert len(ev.name) == 1000
        assert len(ev.slug) == 500
        assert len(ev.city) == 255

    def test_pipeline_catches_data_error_as_drop_item(self, monkeypatch):
        from django.db import DataError
        from scrapy.exceptions import DropItem
        from crawler.items import EventItem, HostItem, FrontierItem
        from crawler.pipelines import EventPipeline, HostPipeline, FrontierPipeline
        from types import SimpleNamespace

        spider = SimpleNamespace(scope="ALL", online_event_rule="strict")
        monkeypatch.setattr(EventPipeline, "_save_event", staticmethod(lambda d: (_ for _ in ()).throw(DataError("too long"))))
        with pytest.raises(DropItem, match="DataError"):
            EventPipeline().process_item(EventItem(luma_id="evt-err", country="IN"), spider)

        monkeypatch.setattr(HostPipeline, "_save_host", staticmethod(lambda d: (_ for _ in ()).throw(DataError("too long"))))
        with pytest.raises(DropItem, match="DataError"):
            HostPipeline().process_item(HostItem(luma_id="usr-err"), spider)

        monkeypatch.setattr(FrontierPipeline, "_save_target", staticmethod(lambda d: (_ for _ in ()).throw(DataError("too long"))))
        with pytest.raises(DropItem, match="DataError"):
            FrontierPipeline().process_item(FrontierItem(url="https://lu.ma/err"), spider)

