"""Spec 004 Data quality page tests (REQ-004-13)."""
import pytest
from django.contrib.auth.models import Group, User
from django.urls import reverse

from accounts.models import AuditLog, InstagramPage, PageMembership, SecurityProfile
from lumacrawl.models import CrawlTarget, Event, Host


def _admin():
    user = User.objects.create_user(username=f"admin-{User.objects.count()}", password="x")
    user.groups.add(Group.objects.get_or_create(name="Admin")[0])
    SecurityProfile.objects.create(user=user, totp_confirmed=True)
    return user


def _event(luma_id, **kwargs):
    defaults = {
        "name": luma_id,
        "slug": luma_id,
        "url": f"https://luma.com/{luma_id}",
        "description": "",
        "categories": [],
        "tags": [],
        "raw_json": {},
    }
    defaults.update(kwargs)
    return Event.objects.create(luma_id=luma_id, **defaults)


@pytest.mark.django_db
class TestQualityPage:
    def test_viewer_cannot_open_quality_page(self):
        from django.test import Client

        user = User.objects.create_user(username="viewer", password="x")
        page = InstagramPage.objects.create(name="P", slug="p")
        PageMembership.objects.create(user=user, page=page, role="Viewer")
        client = Client()
        client.force_login(user)
        assert client.get(reverse("accounts:quality")).status_code == 403

    def test_counts_seeded_problems(self):
        _event("evt-blank")  # no description, no coordinates
        _event("evt-ok", description="Nice", lat=1.0, lng=2.0)
        _event("evt-partial", is_partial=True)
        Host.objects.create(luma_id="usr-1", slug="a", name="Unswept")
        Host.objects.create(luma_id="usr-2", slug="b", name="Swept", past_events_complete=True)
        Host.objects.create(
            luma_id="usr-3", slug="c", name="Opted out",
            past_events_complete=False, opted_out=True, excluded=True,
        )
        CrawlTarget.objects.create(url="https://luma.com/e", kind=CrawlTarget.KIND_EVENT)
        CrawlTarget.objects.create(url="https://lu.ma/e", kind=CrawlTarget.KIND_EVENT)
        CrawlTarget.objects.create(url="https:broken", kind=CrawlTarget.KIND_EVENT)

        from django.test import Client

        client = Client()
        client.force_login(_admin())
        response = client.get(reverse("accounts:quality"))
        assert response.status_code == 200
        problems = response.context["problems"]
        assert problems["descriptions"] == 1
        assert problems["coordinates"] == 1
        assert problems["sweeps"] == 1
        assert problems["targets"]["duplicate_groups"] == 1
        assert problems["targets"]["duplicate_rows"] == 1
        assert problems["targets"]["malformed"] >= 1

    def test_fix_button_runs_matching_command(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            "accounts.quality_views.call_command",
            lambda name, **options: calls.append((name, options)),
        )
        from django.test import Client

        client = Client()
        client.force_login(_admin())
        expected = {
            "descriptions": "retry_blank_descriptions",
            "targets": "clean_targets",
            "sweeps": "enqueue_host_sweeps",
            "coordinates": "geocode_india_events",
        }
        for action, command in expected.items():
            response = client.post(reverse("accounts:quality_fix", args=[action]))
            assert response.status_code == 302
            assert calls[-1][0] == command
        assert AuditLog.objects.filter(action="quality.fix_run").count() == 4

    def test_unknown_fix_action_does_not_run_a_command(self, monkeypatch):
        calls = []
        monkeypatch.setattr(
            "accounts.quality_views.call_command",
            lambda name, **options: calls.append(name),
        )
        from django.test import Client

        client = Client()
        client.force_login(_admin())
        response = client.post(reverse("accounts:quality_fix", args=["nonsense"]))
        assert response.status_code == 302
        assert calls == []

    def test_command_errors_do_not_break_the_page(self, monkeypatch):
        def boom(name, **options):
            raise RuntimeError("network down")

        monkeypatch.setattr("accounts.quality_views.call_command", boom)
        from django.test import Client

        client = Client()
        client.force_login(_admin())
        response = client.post(
            reverse("accounts:quality_fix", args=["sweeps"]), follow=True
        )
        assert response.status_code == 200
        assert b"network down" in response.content
