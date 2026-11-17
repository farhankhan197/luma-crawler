"""tests/test_exclusion.py — Host exclusion command."""
import pytest
from lumacrawl.models import Host, CrawlTarget


@pytest.mark.django_db
class TestExcludeHost:
    def setup_method(self):
        self.host = Host.objects.create(
            luma_id="usr-exclude1",
            slug="testuser",
            name="Test User",
            bio="A bio",
            avatar_url="https://example.com/avatar.jpg",
            website="https://example.com",
            social_links={"twitter": "https://twitter.com/test"},
        )
        CrawlTarget.objects.create(
            url="https://luma.com/user/testuser",
            kind=CrawlTarget.KIND_HOST_PROFILE,
            status=CrawlTarget.STATUS_DONE,
        )

    def test_exclude_clears_profile(self):
        from io import StringIO
        from django.core.management import call_command
        call_command("exclude_host", "testuser", stdout=StringIO())
        self.host.refresh_from_db()
        assert self.host.excluded is True
        assert self.host.name == ""
        assert self.host.bio == ""
        assert self.host.avatar_url == ""
        assert self.host.social_links == {}

    def test_exclude_blocks_target(self):
        from io import StringIO
        from django.core.management import call_command
        call_command("exclude_host", "testuser", stdout=StringIO())
        target = CrawlTarget.objects.get(url="https://luma.com/user/testuser")
        assert target.status == CrawlTarget.STATUS_BLOCKED

    def test_exclude_sets_opt_out_fields(self):
        from io import StringIO
        from django.core.management import call_command
        call_command("exclude_host", "testuser", "--reason", "owner request", stdout=StringIO())
        self.host.refresh_from_db()
        assert self.host.opted_out is True
        assert self.host.opted_out_at is not None
        assert self.host.opt_out_reason == "owner request"

    def test_profile_pipeline_does_not_repopulate_excluded_host(self):
        from io import StringIO
        from django.core.management import call_command
        from crawler.pipelines import HostPipeline

        call_command("exclude_host", "testuser", stdout=StringIO())
        HostPipeline._save_host({
            "luma_id": "usr-exclude1", "kind": "user", "slug": "testuser",
            "name": "Test User", "bio": "A bio", "social_links": {},
            "raw_json": {"name": "Test User"},
        })
        self.host.refresh_from_db()
        assert self.host.name == ""
        assert self.host.raw_json == {}
        assert self.host.excluded is True

    def test_event_pipeline_keeps_excluded_host_cleared(self):
        from io import StringIO
        from django.core.management import call_command
        from crawler.pipelines import EventPipeline
        from lumacrawl.models import EventHost

        call_command("exclude_host", "testuser", stdout=StringIO())
        EventPipeline._save_event({
            "luma_id": "evt-excluded-link", "slug": "e", "url": "https://luma.com/e",
            "name": "E", "description": "", "hosts": [{
                "luma_id": "usr-exclude1", "slug": "testuser", "name": "Test User",
                "kind": "user", "role": "creator", "raw_json": {},
            }],
            "raw_json": {"api_id": "evt-excluded-link"}, "partial": False,
        })
        self.host.refresh_from_db()
        assert self.host.name == ""
        assert EventHost.objects.filter(host=self.host, event__luma_id="evt-excluded-link").exists()

    def test_purge_removes_events(self):
        from io import StringIO
        from django.core.management import call_command
        from lumacrawl.models import Event, EventHost

        # Create an event by this host
        event = Event.objects.create(
            luma_id="evt-purge1", slug="purge-event", name="Purge Event", content_hash="abc"
        )
        EventHost.objects.create(event=event, host=self.host, role="creator")

        call_command("purge_host", "testuser", stdout=StringIO())
        assert not Event.objects.filter(luma_id="evt-purge1").exists()
        self.host.refresh_from_db()
        assert self.host.excluded is True
