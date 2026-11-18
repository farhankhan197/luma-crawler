from django.contrib.auth.models import Group, User
from django.test import TestCase

from accounts.models import InstagramPage, PageMembership
from accounts.permissions import ACTIONS, PERMISSION_TABLE, can


EXPECTED_GRANTS = {
    "manage_users": {"Admin": True, "Scraper Operator": False, "Page Manager": "invite_own_pages", "Approver": False, "Editor": False, "Viewer": False},
    "connect_account": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": False, "Editor": False, "Viewer": False},
    "run_scraper": {"Admin": True, "Scraper Operator": True, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "manage_schedules": {"Admin": True, "Scraper Operator": True, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "manage_crawl_scope": {"Admin": True, "Scraper Operator": True, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "manage_request_rate": {"Admin": True, "Scraper Operator": False, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "manage_queue": {"Admin": True, "Scraper Operator": True, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "manage_proxies": {"Admin": True, "Scraper Operator": False, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "submit_missed_urls": {"Admin": True, "Scraper Operator": True, "Page Manager": True, "Approver": False, "Editor": False, "Viewer": False},
    "browse_events_hosts": {"Admin": True, "Scraper Operator": True, "Page Manager": True, "Approver": True, "Editor": True, "Viewer": True},
    "edit_routing": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": False, "Editor": False, "Viewer": False},
    "edit_drafts": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": "own_pages", "Editor": "own_pages", "Viewer": False},
    "approve_posts": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": "own_pages", "Editor": False, "Viewer": False},
    "manage_scheduled_posts": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": "own_pages", "Editor": False, "Viewer": False},
    "opt_out_hosts": {"Admin": True, "Scraper Operator": True, "Page Manager": "own_pages", "Approver": False, "Editor": False, "Viewer": False},
    "view_analytics": {"Admin": True, "Scraper Operator": True, "Page Manager": "own_pages", "Approver": "own_pages", "Editor": "own_pages", "Viewer": "own_pages"},
    "view_audit_log": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": False, "Editor": False, "Viewer": False},
    "manage_system": {"Admin": True, "Scraper Operator": False, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "manage_categories": {"Admin": True, "Scraper Operator": False, "Page Manager": False, "Approver": False, "Editor": False, "Viewer": False},
    "review_events": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": "own_pages", "Editor": "own_pages", "Viewer": False},
    "manage_routing_rules": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": False, "Editor": False, "Viewer": False},
    "manage_templates": {"Admin": True, "Scraper Operator": False, "Page Manager": "own_pages", "Approver": False, "Editor": False, "Viewer": False},
    "manage_blocklists": {"Admin": True, "Scraper Operator": True, "Page Manager": "own_pages", "Approver": False, "Editor": False, "Viewer": False},
}


class RoleMatrixTests(TestCase):
    def setUp(self):
        self.page_a = InstagramPage.objects.create(name="Page A", slug="page-a")
        self.page_b = InstagramPage.objects.create(name="Page B", slug="page-b")
        self.users = {}
        for role in ("Admin", "Scraper Operator"):
            user = User.objects.create_user(username=role.lower().replace(" ", "_"), password="x")
            user.groups.add(Group.objects.get_or_create(name=role)[0])
            self.users[role] = user
        for role in ("Page Manager", "Approver", "Editor", "Viewer"):
            user = User.objects.create_user(username=role.lower().replace(" ", "_"), password="x")
            PageMembership.objects.create(user=user, page=self.page_a, role=role)
            self.users[role] = user

    def test_single_data_table_matches_platform_role_matrix(self):
        assert PERMISSION_TABLE == EXPECTED_GRANTS
        assert set(PERMISSION_TABLE) == set(ACTIONS)

    def test_every_role_action_pair_matches_platform_matrix(self):
        for action, grants in EXPECTED_GRANTS.items():
            for role, grant in grants.items():
                page = self.page_a if role in {"Page Manager", "Approver", "Editor", "Viewer"} else None
                expected = grant is True or grant in ("own_pages", "invite_own_pages")
                assert can(self.users[role], action, page=page) is expected, (role, action, grant)

    def test_page_scoped_grants_do_not_cross_pages(self):
        for role in ("Page Manager", "Approver", "Editor", "Viewer"):
            user = self.users[role]
            for action, grants in EXPECTED_GRANTS.items():
                grant = grants[role]
                if grant in ("own_pages", "invite_own_pages"):
                    assert can(user, action, page=self.page_a)
                    assert not can(user, action, page=self.page_b)

    def test_page_permissions_without_page_argument_require_membership(self):
        for role in ("Page Manager", "Approver", "Editor", "Viewer"):
            user = self.users[role]
            for action, grant in ((action, grants[role]) for action, grants in EXPECTED_GRANTS.items()):
                if grant is True or grant in ("own_pages", "invite_own_pages"):
                    assert can(user, action)
                else:
                    assert not can(user, action)
    def test_page_defaults_to_practice_and_slug_is_immutable(self):
        page = InstagramPage.objects.create(name="New page", slug="new-page")
        assert page.status == InstagramPage.STATUS_PRACTICE
        page.name = "Renamed"
        page.save()
        page.slug = "changed"
        with self.assertRaisesMessage(ValueError, "slug cannot be changed"):
            page.save()
        assert InstagramPage.objects.filter(slug="new-page").exists()

