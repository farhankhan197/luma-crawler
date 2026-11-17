"""Spec 004 enqueue_host_sweeps command tests."""
from io import StringIO

import pytest
from django.core.management import call_command

from lumacrawl.models import CrawlTarget, Host


@pytest.mark.django_db
class TestEnqueueHostSweeps:
    def _host(self, luma_id, kind=Host.KIND_USER, slug="person", **kwargs):
        return Host.objects.create(luma_id=luma_id, kind=kind, slug=slug, **kwargs)

    def test_dry_run_creates_nothing(self):
        self._host("usr-1")
        out = StringIO()
        call_command("enqueue_host_sweeps", stdout=out)
        assert CrawlTarget.objects.count() == 0
        assert "Dry run" in out.getvalue()

    def test_apply_creates_profile_target_once(self):
        self._host("usr-1", slug="alice")
        call_command("enqueue_host_sweeps", "--apply", stdout=StringIO())
        target = CrawlTarget.objects.get()
        assert target.kind == CrawlTarget.KIND_HOST_PROFILE
        assert target.url == "https://luma.com/user/alice"
        assert target.luma_id == "usr-1"

        call_command("enqueue_host_sweeps", "--apply", stdout=StringIO())
        assert CrawlTarget.objects.count() == 1

    def test_calendar_host_gets_calendar_target(self):
        self._host("cal-1", kind=Host.KIND_CALENDAR, slug="calendar-slug")
        call_command("enqueue_host_sweeps", "--apply", stdout=StringIO())
        target = CrawlTarget.objects.get()
        assert target.kind == CrawlTarget.KIND_HOST_CALENDAR
        assert target.url == "https://luma.com/calendar-slug"

    def test_personal_calendar_adds_both_routes(self):
        calendar = self._host("cal-1", kind=Host.KIND_CALENDAR, slug="", name="Personal")
        self._host("usr-1", slug="alice", personal_calendar=calendar)
        call_command("enqueue_host_sweeps", "--apply", stdout=StringIO())
        kinds = set(CrawlTarget.objects.values_list("kind", flat=True))
        assert kinds == {CrawlTarget.KIND_HOST_PROFILE, CrawlTarget.KIND_HOST_CALENDAR}
        calendar_target = CrawlTarget.objects.get(kind=CrawlTarget.KIND_HOST_CALENDAR)
        assert calendar_target.url == "https://luma.com/calendar/cal-1"

    def test_excluded_hosts_are_skipped(self):
        self._host("usr-1", excluded=True)
        call_command("enqueue_host_sweeps", "--apply", stdout=StringIO())
        assert CrawlTarget.objects.count() == 0
