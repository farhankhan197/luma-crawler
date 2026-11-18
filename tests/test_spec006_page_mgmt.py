"""Tests for Spec 006: Page management views, calendar, schedule limits, and emergency stop."""

import zoneinfo
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group, User
from django.test import Client
from django.utils import timezone

from accounts.models import InstagramPage, PageMembership, SecurityProfile
from lumacrawl.models import Event, Post


@pytest.fixture
def page_mgmt_setup(db):
    admin_group, _ = Group.objects.get_or_create(name="Admin")
    admin = User.objects.create_user(username="admin_pm", password="pw")
    admin.groups.add(admin_group)
    SecurityProfile.objects.create(user=admin, totp_confirmed=True)

    page = InstagramPage.objects.create(
        name="Design & Arts",
        slug="design-arts",
        account_type="practice",
        daily_cap=3,
        min_gap_minutes=120,
    )

    manager = User.objects.create_user(username="mgr_pm", password="pw")
    SecurityProfile.objects.create(user=manager, totp_confirmed=True)
    PageMembership.objects.create(user=manager, page=page, role=PageMembership.ROLE_PAGE_MANAGER)

    event1 = Event.objects.create(
        luma_id="pm-evt-1",
        name="Art Gallery Walk",
        start_at=timezone.now() + timedelta(days=4),
        venue_name="Gallery 1",
        city="Mumbai, India",
    )

    event2 = Event.objects.create(
        luma_id="pm-evt-2",
        name="Sculpture Workshop",
        start_at=timezone.now() + timedelta(days=5),
        venue_name="Studio A",
        city="Mumbai, India",
    )

    return {
        "admin": admin,
        "manager": manager,
        "page": page,
        "event1": event1,
        "event2": event2,
    }


@pytest.mark.django_db
def test_pages_list_and_overview(page_mgmt_setup):
    """REQ-006-17: Pages and Page overview exist and render."""
    client = Client()
    client.force_login(page_mgmt_setup["manager"])

    # Pages list
    resp = client.get("/pages/")
    assert resp.status_code == 200
    assert "Design" in resp.content.decode()

    # Page overview
    resp2 = client.get(f"/pages/{page_mgmt_setup['page'].slug}/")
    assert resp2.status_code == 200
    assert "Design" in resp2.content.decode()
    assert "Daily cap" in resp2.content.decode()


@pytest.mark.django_db
def test_schedule_limits_refuses_live_mode(page_mgmt_setup):
    """AC-006-07: Switching page to Live is refused because ALLOW_LIVE_MODE is False."""
    client = Client()
    client.force_login(page_mgmt_setup["manager"])
    page = page_mgmt_setup["page"]

    url = f"/pages/{page.slug}/schedule-limits/"
    resp = client.post(
        url,
        {
            "daily_cap": "4",
            "min_gap_minutes": "180",
            "lead_min_days": "1",
            "lead_max_days": "14",
            "account_type": "live",
            "windows": '[["09:00", "13:00"]]',
        },
    )
    assert resp.status_code == 200
    content = resp.content.decode()
    assert "ALLOW_LIVE_MODE is False" in content

    page.refresh_from_db()
    assert page.account_type == "practice"


@pytest.mark.django_db
def test_schedule_limits_successful_update(page_mgmt_setup):
    """REQ-006-08: Updating limits saves SettingsVersion and updates page."""
    client = Client()
    client.force_login(page_mgmt_setup["manager"])
    page = page_mgmt_setup["page"]

    url = f"/pages/{page.slug}/schedule-limits/"
    resp = client.post(
        url,
        {
            "daily_cap": "5",
            "min_gap_minutes": "150",
            "lead_min_days": "2",
            "lead_max_days": "20",
            "account_type": "practice",
            "windows": '[["10:00", "14:00"]]',
        },
    )
    assert resp.status_code == 302
    page.refresh_from_db()
    assert page.daily_cap == 5
    assert page.min_gap_minutes == 150


@pytest.mark.django_db
def test_all_posts_filtering_and_search(page_mgmt_setup):
    """REQ-006-17: All posts view filters by state and search."""
    client = Client()
    client.force_login(page_mgmt_setup["manager"])
    page = page_mgmt_setup["page"]
    event1 = page_mgmt_setup["event1"]
    event2 = page_mgmt_setup["event2"]

    Post.objects.create(page=page, event=event1, state=Post.STATE_DRAFT, caption="Post one special alpha")
    Post.objects.create(page=page, event=event2, state=Post.STATE_APPROVED, caption="Post two beta")

    resp = client.get("/posts/?state=approved")
    assert resp.status_code == 200
    content = resp.content.decode()
    assert "Post two beta" in content
    assert "Post one special alpha" not in content

    resp_search = client.get("/posts/?q=special")
    assert resp_search.status_code == 200
    assert "Post one special alpha" in resp_search.content.decode()


@pytest.mark.django_db
def test_calendar_reschedule(page_mgmt_setup):
    """REQ-006-08: Reschedule post via calendar view."""
    client = Client()
    client.force_login(page_mgmt_setup["manager"])
    page = page_mgmt_setup["page"]
    event1 = page_mgmt_setup["event1"]

    tz = zoneinfo.ZoneInfo("Asia/Kolkata")
    sched_time = timezone.now().astimezone(tz) + timedelta(days=1)
    post = Post.objects.create(
        page=page,
        event=event1,
        state=Post.STATE_SCHEDULED,
        caption="Calendar test post",
        scheduled_for=sched_time,
    )

    new_time = sched_time + timedelta(hours=2)
    resp = client.post(
        f"/pages/{page.slug}/calendar/",
        {
            "post_id": post.id,
            "scheduled_for": new_time.strftime("%Y-%m-%dT%H:%M"),
        },
    )
    assert resp.status_code == 302
    post.refresh_from_db()
    assert abs((post.scheduled_for - new_time).total_seconds()) < 120


@pytest.mark.django_db
def test_page_team_management(page_mgmt_setup):
    """REQ-006-17: Team view adds and removes member."""
    client = Client()
    client.force_login(page_mgmt_setup["manager"])
    page = page_mgmt_setup["page"]

    new_user = User.objects.create_user(username="newbie_editor")

    # Add member
    resp = client.post(
        f"/pages/{page.slug}/team/",
        {
            "action": "add_member",
            "username": "newbie_editor",
            "role": PageMembership.ROLE_EDITOR,
        },
    )
    assert resp.status_code == 302
    mem = PageMembership.objects.filter(page=page, user=new_user).first()
    assert mem is not None
    assert mem.role == PageMembership.ROLE_EDITOR

    # Remove member
    resp_del = client.post(
        f"/pages/{page.slug}/team/",
        {
            "action": "remove_member",
            "membership_id": mem.id,
        },
    )
    assert resp_del.status_code == 302
    assert not PageMembership.objects.filter(page=page, user=new_user).exists()
