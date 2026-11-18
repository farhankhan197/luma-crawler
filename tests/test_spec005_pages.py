"""Spec 005 pages, permissions and audit (REQ-005-05, 06, 11; AC-005-04)."""
import pytest
from django.contrib.auth.models import Group, User
from django.urls import reverse

from accounts.models import AuditLog, InstagramPage, PageMembership, SecurityProfile
from lumacrawl.models import (
    BlocklistKeyword, Category, Event, PageCategory, RoutingDecision, RoutingRule,
    SettingsVersion, Template,
)


def user_with_role(role):
    user = User.objects.create_user(username=f"user-{role}-{User.objects.count()}", password="x")
    if role in {"Admin", "Scraper Operator"}:
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        if role == "Admin":
            SecurityProfile.objects.create(user=user, totp_confirmed=True)
    return user


def member(role, page):
    user = User.objects.create_user(username=f"member-{role}-{User.objects.count()}", password="x")
    PageMembership.objects.create(user=user, page=page, role=role)
    return user


def make_page(name="Tech Events", slug="tech-events"):
    page = InstagramPage.objects.create(
        name=name, slug=slug, status=InstagramPage.STATUS_PRACTICE, geography=["IN"],
    )
    category = Category.objects.create(slug=f"tech-{slug}", name="Tech", hashtags=["#Tech"])
    PageCategory.objects.create(page=page, category=category)
    Template.objects.create(
        page=page, kind=Template.KIND_CAPTION,
        definition={"body": "{title}\n\nHosted by {host}\n\n{link}\n\n{hashtags}",
                    "alt": "Poster for {title}.", "hashtags": ["#Tech"]},
    )
    Template.objects.create(
        page=page, kind=Template.KIND_IMAGE,
        definition={"html": "<div>{title}</div>", "css": "div{color:#fff;}"},
    )
    return page, category


def make_event(luma_id="evt-1", **kwargs):
    from django.utils import timezone

    defaults = dict(
        name="AI night", url=f"https://lu.ma/{luma_id}", city="Bengaluru", country="IN",
        start_at=timezone.now() + timezone.timedelta(days=5), categories=["tech"],
        tags=["ai"], is_partial=False,
    )
    defaults.update(kwargs)
    return Event.objects.create(luma_id=luma_id, **defaults)


@pytest.mark.django_db
class TestPermissions:
    @pytest.mark.parametrize("name", [
        "routing_categories", "needs_review", "routing_rules", "routing_templates", "blocklists",
    ])
    def test_admin_can_open_every_routing_page(self, name, client):
        admin = user_with_role("Admin")
        client.force_login(admin)
        assert client.get(reverse(f"accounts:{name}")).status_code == 200

    @pytest.mark.parametrize("name", [
        "routing_categories", "needs_review", "routing_rules", "routing_templates", "blocklists",
    ])
    def test_viewer_is_forbidden(self, name, client):
        page, _ = make_page()
        viewer = member("Viewer", page)
        client.force_login(viewer)
        assert client.get(reverse(f"accounts:{name}")).status_code == 403

    def test_anonymous_is_redirected(self, client):
        response = client.get(reverse("accounts:needs_review"))
        assert response.status_code == 302
        assert "login" in response["Location"]


@pytest.mark.django_db
class TestCategoriesPage:
    def test_saving_category_is_audited(self, client):
        admin = user_with_role("Admin")
        client.force_login(admin)
        response = client.post(reverse("accounts:routing_categories"), {
            "action": "save", "slug": "cooking", "name": "Food & Drink",
            "keywords": "food, chef", "hashtags": "#Food", "weight": "1.5", "is_launch": "on",
        })
        assert response.status_code == 302
        category = Category.objects.get(slug="cooking")
        assert category.keywords == ["food", "chef"]
        assert category.is_launch is True
        assert AuditLog.objects.filter(action="category.saved").exists()

    def test_linking_category_to_page_is_audited(self, client):
        page, _ = make_page()
        admin = user_with_role("Admin")
        client.force_login(admin)
        category = Category.objects.create(slug="ai", name="AI")
        client.post(reverse("accounts:routing_categories"), {
            "action": "link_page", "category": category.pk, "page": page.pk,
        })
        assert PageCategory.objects.filter(page=page, category=category).exists()
        assert AuditLog.objects.filter(action="category.page_linked").exists()


@pytest.mark.django_db
class TestReviewPage:
    def test_lists_middle_band_event_and_dismisses(self, client):
        page, category = make_page()
        event = make_event(categories=["tech"], tags=[], name="Quiet")
        RoutingDecision.objects.create(
            event=event, page=page, outcome=RoutingDecision.OUTCOME_REVIEW,
            score=40, reason="middle band",
        )
        admin = user_with_role("Admin")
        client.force_login(admin)
        response = client.get(reverse("accounts:needs_review"))
        assert b"Quiet" in response.content
        client.post(reverse("accounts:needs_review"), {"action": "dismiss", "event": event.pk})
        event.refresh_from_db()
        assert event.review_dismissed is True
        assert AuditLog.objects.filter(action="event.review_dismissed").exists()

    def test_assigning_category_updates_event(self, client):
        page, category = make_page()
        event = make_event(categories=[], tags=[])
        admin = user_with_role("Admin")
        client.force_login(admin)
        client.post(reverse("accounts:needs_review"), {
            "action": "assign_category", "event": event.pk, "category": category.pk,
        })
        event.refresh_from_db()
        assert category.slug in event.categories
        assert event.review_dismissed is True


@pytest.mark.django_db
class TestRoutingRules:
    def test_test_button_writes_nothing_and_lists_matches(self, client):
        page, _ = make_page()
        make_event(name="AI Founders Meetup")
        admin = user_with_role("Admin")
        client.force_login(admin)
        response = client.post(reverse("accounts:routing_rules"), {
            "action": "test", "page": page.pk, "name": "AI",
            "text_any": "founders", "category_any": "", "city_in": "", "text_not": "",
        })
        assert response.status_code == 200
        assert b"AI Founders Meetup" in response.content
        assert RoutingRule.objects.count() == 0

    def test_save_and_revert_restore_earlier_conditions(self, client):
        page, _ = make_page()
        admin = user_with_role("Admin")
        client.force_login(admin)
        client.post(reverse("accounts:routing_rules"), {
            "action": "save", "page": page.pk, "name": "First rule",
            "text_any": "python", "category_any": "", "city_in": "", "text_not": "", "enabled": "on",
        })
        rule = RoutingRule.objects.get()
        version = SettingsVersion.objects.get(model="RoutingRule")
        client.post(reverse("accounts:routing_rules"), {
            "action": "save", "rule_id": rule.pk, "page": page.pk, "name": "Changed",
            "text_any": "rust", "category_any": "", "city_in": "", "text_not": "", "enabled": "on",
        })
        rule.refresh_from_db()
        assert rule.name == "Changed"
        client.post(reverse("accounts:routing_rules"), {
            "action": "revert", "rule_id": rule.pk, "version": version.pk,
        })
        rule.refresh_from_db()
        assert rule.name == "First rule"
        assert rule.conditions["text_any"] == ["python"]
        assert AuditLog.objects.filter(action="routing_rule.reverted").exists()


@pytest.mark.django_db
class TestTemplatesPage:
    def test_saving_caption_creates_new_version_and_history(self, client):
        page, _ = make_page()
        admin = user_with_role("Admin")
        client.force_login(admin)
        response = client.post(reverse("accounts:routing_templates"), {
            "action": "save", "page": page.pk, "kind": "caption",
            "body": "{title}\n\n{link}", "alt": "Alt", "hashtags": "#A, #B",
        })
        assert response.status_code == 302
        versions = list(page.templates.filter(kind="caption").order_by("version"))
        assert [template.version for template in versions] == [1, 2]
        assert versions[0].is_active is False
        assert versions[1].definition["hashtags"] == ["#A", "#B"]
        assert AuditLog.objects.filter(action="template.saved").exists()


@pytest.mark.django_db
class TestBlocklistsPage:
    def test_add_and_remove_keyword(self, client):
        admin = user_with_role("Admin")
        client.force_login(admin)
        client.post(reverse("accounts:blocklists"), {"action": "add_keyword", "keyword": "webinar"})
        keyword = BlocklistKeyword.objects.get()
        assert AuditLog.objects.filter(action="blocklist.keyword_added").exists()
        client.post(reverse("accounts:blocklists"), {
            "action": "remove_keyword", "keyword_id": keyword.pk,
        })
        assert not BlocklistKeyword.objects.exists()
