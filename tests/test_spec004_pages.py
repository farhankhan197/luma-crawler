"""Spec 004 data pages: Events, Event detail, Hosts, Host detail, exports."""
import io
import zipfile

import pytest
from django.contrib.auth.models import Group, User
from django.urls import reverse

from accounts.models import InstagramPage, PageMembership, SecurityProfile
from lumacrawl.models import CrawlTarget, Event, EventHost, Host


def _user(role=None, **kwargs):
    user = User.objects.create_user(
        username=f"user-{User.objects.count()}", password="x", **kwargs
    )
    if role in {"Admin", "Scraper Operator"}:
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        if role == "Admin":
            SecurityProfile.objects.create(user=user, totp_confirmed=True)
    elif role == "Viewer":
        page = InstagramPage.objects.create(name=f"Page {user.pk}", slug=f"page-{user.pk}")
        PageMembership.objects.create(user=user, page=page, role="Viewer")
    return user


def _event(luma_id, **kwargs):
    defaults = {
        "name": f"Event {luma_id}",
        "slug": luma_id,
        "url": f"https://luma.com/{luma_id}",
        "description": "",
        "city": "New Delhi",
        "country": "IN",
        "categories": [],
        "tags": [],
        "raw_json": {"api_id": luma_id},
    }
    defaults.update(kwargs)
    return Event.objects.create(luma_id=luma_id, **defaults)


@pytest.mark.django_db
class TestEventsPage:
    def test_requires_authentication(self):
        from django.test import Client

        response = Client().get(reverse("accounts:events"))
        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    def test_filters_by_search_and_city(self):
        _event("evt-a", name="Delhi Rooftop Party", city="New Delhi")
        _event("evt-b", name="Mumbai Meetup", city="Mumbai")
        client = self._client()
        response = client.get(reverse("accounts:events"), {"q": "rooftop"})
        assert response.status_code == 200
        assert b"Delhi Rooftop Party" in response.content
        assert b"Mumbai Meetup" not in response.content

        response = client.get(reverse("accounts:events"), {"city": "Mumbai"})
        assert b"Mumbai Meetup" in response.content
        assert b"Delhi Rooftop Party" not in response.content

    def test_filters_by_free_price_and_route(self):
        _event("evt-free", is_free=True, discovered_via=Event.VIA_CALENDAR)
        _event("evt-paid", is_free=False, discovered_via=Event.VIA_PROFILE)
        client = self._client()
        response = client.get(reverse("accounts:events"), {"price": "free"})
        assert b"Event evt-free" in response.content
        assert b"Event evt-paid" not in response.content

        response = client.get(reverse("accounts:events"), {"via": "profile"})
        assert b"Event evt-paid" in response.content
        assert b"Event evt-free" not in response.content

    def test_category_filter(self):
        _event("evt-tech", categories=["tech"])
        _event("evt-music", categories=["music"])
        client = self._client()
        response = client.get(reverse("accounts:events"), {"category": "tech"})
        assert b"Event evt-tech" in response.content
        assert b"Event evt-music" not in response.content

    def test_csv_export_is_streamed_and_filtered(self):
        _event("evt-csv", name="CSV Event", city="Pune")
        _event("evt-other", name="Other Event", city="Mumbai")
        client = self._client()
        response = client.get(
            reverse("accounts:events"), {"export": "csv", "city": "Pune"}
        )
        assert response.status_code == 200
        assert response["Content-Type"].startswith("text/csv")
        body = b"".join(response.streaming_content).decode()
        assert "CSV Event" in body
        assert "Other Event" not in body

    def test_xlsx_export_is_a_valid_workbook(self):
        _event("evt-xlsx", name="Sheet Event")
        client = self._client()
        response = client.get(reverse("accounts:events"), {"export": "xlsx"})
        assert response.status_code == 200
        assert "spreadsheetml" in response["Content-Type"]
        payload = b"".join(response.streaming_content)
        assert payload[:2] == b"PK"
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            assert "xl/workbook.xml" in archive.namelist()

    def test_pagination_keeps_filters(self):
        for index in range(55):
            _event(f"evt-page-{index}", name=f"Paged {index}", city="Delhi")
        _event("evt-page-hidden", name="Hidden Paged", city="Mumbai")
        client = self._client()
        response = client.get(reverse("accounts:events"), {"city": "Delhi"})
        assert response.status_code == 200
        assert b"?city=Delhi&page=2" in response.content
        response = client.get(
            reverse("accounts:events"), {"city": "Delhi", "page": "2"}
        )
        assert b"Paged" in response.content
        assert b"Hidden Paged" not in response.content

    @staticmethod
    def _client(role="Viewer"):
        from django.test import Client

        client = Client()
        user = _user(role)
        client.force_login(user)
        return client


@pytest.mark.django_db
class TestEventDetail:
    def test_hosts_and_snapshot_visible_to_operator(self):
        event = _event("evt-detail", name="Detail Event")
        host = Host.objects.create(luma_id="usr-1", slug="alice", name="Alice")
        EventHost.objects.create(event=event, host=host, role=EventHost.ROLE_CREATOR)

        from django.test import Client
        client = Client()
        client.force_login(_user("Scraper Operator"))
        response = client.get(reverse("accounts:event_detail", args=[event.pk]))
        assert response.status_code == 200
        assert b"Alice" in response.content
        assert b"Creator" in response.content

    def test_raw_data_hidden_from_viewer(self):
        event = _event("evt-viewer", raw_json={"secret_marker": "hidden"})
        from django.test import Client
        client = Client()
        client.force_login(_user("Viewer"))
        response = client.get(reverse("accounts:event_detail", args=[event.pk]))
        assert response.status_code == 200
        assert b"secret_marker" not in response.content


@pytest.mark.django_db
class TestHostsPage:
    def test_lists_and_filters_hosts(self):
        Host.objects.create(luma_id="usr-1", slug="alice", name="Alice Host", past_events_complete=True)
        Host.objects.create(luma_id="cal-1", kind=Host.KIND_CALENDAR, slug="cal", name="Zed Calendar")

        from django.test import Client
        client = Client()
        client.force_login(_user("Viewer"))
        response = client.get(reverse("accounts:hosts"), {"sweep": "incomplete"})
        assert response.status_code == 200
        assert b"Zed Calendar" in response.content
        assert b"Alice Host" not in response.content

        response = client.get(reverse("accounts:hosts"), {"kind": "user"})
        assert b"Alice Host" in response.content
        assert b"Zed Calendar" not in response.content

    def test_host_detail_lists_events(self):
        host = Host.objects.create(luma_id="usr-1", slug="alice", name="Alice")
        event = _event("evt-1", name="Hosted Event")
        EventHost.objects.create(event=event, host=host, role=EventHost.ROLE_CREATOR)

        from django.test import Client
        client = Client()
        client.force_login(_user("Viewer"))
        response = client.get(reverse("accounts:host_detail", args=[host.pk]))
        assert response.status_code == 200
        assert b"Hosted Event" in response.content


@pytest.mark.django_db
class TestResweep:
    def test_viewer_is_denied(self):
        host = Host.objects.create(luma_id="usr-1", slug="alice", name="Alice")
        from django.test import Client
        client = Client()
        client.force_login(_user("Viewer"))
        response = client.post(reverse("accounts:resweep_host", args=[host.pk]))
        assert response.status_code == 403
        assert CrawlTarget.objects.count() == 0

    @pytest.mark.parametrize("role", ["Admin", "Scraper Operator"])
    def test_operator_requeues_targets(self, role):
        host = Host.objects.create(luma_id="usr-1", slug="alice", name="Alice")
        CrawlTarget.objects.create(
            url="https://luma.com/user/alice", kind=CrawlTarget.KIND_HOST_PROFILE,
            status=CrawlTarget.STATUS_DONE,
        )
        from django.test import Client
        client = Client()
        client.force_login(_user(role))
        response = client.post(reverse("accounts:resweep_host", args=[host.pk]))
        assert response.status_code == 302
        target = CrawlTarget.objects.get(url="https://luma.com/user/alice")
        assert target.status == CrawlTarget.STATUS_PENDING
        assert target.priority >= 90

    def test_opted_out_host_refuses_resweep(self):
        host = Host.objects.create(
            luma_id="usr-1", slug="alice", opted_out=True, excluded=True,
        )
        from django.test import Client
        client = Client()
        client.force_login(_user("Admin"))
        response = client.post(reverse("accounts:resweep_host", args=[host.pk]))
        assert response.status_code == 302
        assert CrawlTarget.objects.count() == 0
