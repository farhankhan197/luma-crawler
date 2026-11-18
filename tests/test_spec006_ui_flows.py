"""Tests for Spec 006 UI flows: Review queue, bulk approve, 10-min undo, post detail, diffs, comments, suggestions."""

from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from accounts.models import AuditLog, InstagramPage, PageMembership, SecurityProfile
from lumacrawl.models import Event, Post, PostComment, RoutingRule, SettingsVersion
from lumacrawl.post_state import transition


@pytest.mark.django_db
class TestUIFlows:
    @pytest.fixture(autouse=True)
    def setup_fixtures(self, client):
        self.client = client
        self.page = InstagramPage.objects.create(
            name="UI Test Page",
            slug="ui-test-page",
            daily_cap=2,
            min_gap_minutes=180,
        )

        self.approver = User.objects.create_user(username="approver_ui", password="password123")
        SecurityProfile.objects.create(user=self.approver, totp_confirmed=True)
        PageMembership.objects.create(page=self.page, user=self.approver, role=PageMembership.ROLE_APPROVER)

        self.editor = User.objects.create_user(username="editor_ui", password="password123")
        PageMembership.objects.create(page=self.page, user=self.editor, role=PageMembership.ROLE_EDITOR)

        self.outsider = User.objects.create_user(username="outsider_ui", password="password123")

        self.event = Event.objects.create(
            luma_id="event_ui_1",
            name="UI Test Event",
            city="Bengaluru",
            venue_name="Tech Park",
            start_at=timezone.now() + timedelta(days=10),
            is_free=True,
        )

        self.post = Post.objects.create(
            page=self.page,
            event=self.event,
            state=Post.STATE_IN_REVIEW,
            caption="Drafted caption for event",
            image_url="https://example.com/test.jpg",
            event_snapshot={
                "name": "UI Test Event",
                "start_at": self.event.start_at.isoformat(),
                "venue_name": "Old Venue",
                "is_free": True,
            },
        )

    def test_review_queue_permissions(self):
        """Only approvers and managers can access review queue."""
        url = reverse("accounts:review_queue")

        # Anonymous redirected
        resp = self.client.get(url)
        assert resp.status_code in (302, 403)

        # Outsider forbidden
        self.client.force_login(self.outsider)
        resp = self.client.get(url)
        assert resp.status_code == 403

        # Approver allowed
        self.client.force_login(self.approver)
        resp = self.client.get(url)
        assert resp.status_code == 200
        assert "Review queue" in resp.content.decode()

    def test_review_queue_filters_and_modes(self):
        """Review queue filters by city and displays one-by-one mode."""
        self.client.force_login(self.approver)

        # List view with city filter
        resp = self.client.get(reverse("accounts:review_queue"), {"city": "Bengaluru"})
        assert resp.status_code == 200
        assert "UI Test Event" in resp.content.decode()

        # One-by-one mode
        resp = self.client.get(reverse("accounts:review_queue"), {"mode": "one-by-one", "idx": 0})
        assert resp.status_code == 200
        assert "one-by-one" in resp.content.decode()
        assert "Drafted caption for event" in resp.content.decode()

    def test_bulk_approve_and_ten_minute_undo(self):
        """Bulk approve multiple posts and undo within 10 minutes."""
        self.client.force_login(self.approver)

        post2 = Post.objects.create(
            page=self.page,
            state=Post.STATE_IN_REVIEW,
            caption="Second post in review",
        )

        bulk_url = reverse("accounts:bulk_approve")
        resp = self.client.post(bulk_url, {"selected_posts": [self.post.pk, post2.pk]})
        assert resp.status_code == 302

        self.post.refresh_from_db()
        post2.refresh_from_db()
        assert self.post.state in (Post.STATE_APPROVED, Post.STATE_SCHEDULED)
        assert post2.state in (Post.STATE_APPROVED, Post.STATE_SCHEDULED)

        # Check undo log exists
        undo_log = AuditLog.objects.filter(action="post.bulk_approved").first()
        assert undo_log is not None

        # Undo the bulk action
        undo_url = reverse("accounts:undo_bulk", kwargs={"log_id": undo_log.pk})
        undo_resp = self.client.post(undo_url)
        assert undo_resp.status_code == 302

        self.post.refresh_from_db()
        post2.refresh_from_db()
        assert self.post.state == Post.STATE_IN_REVIEW
        assert post2.state == Post.STATE_IN_REVIEW

    def test_rejection_suggestions_and_one_click_rule(self):
        """5 similar rejections trigger suggestion; one-click apply creates versioned RoutingRule."""
        # Give approver Page Manager role so they can manage routing rules
        PageMembership.objects.filter(page=self.page, user=self.approver).update(role=PageMembership.ROLE_PAGE_MANAGER)

        # Create 5 rejections with keyword 'webinar'
        for i in range(5):
            p = Post.objects.create(page=self.page, state=Post.STATE_IN_REVIEW, caption=f"Event {i}")
            transition(p, Post.STATE_REJECTED, actor=self.approver, reason="Low quality: unwanted webinar session")

        self.client.force_login(self.approver)
        resp = self.client.get(reverse("accounts:review_queue"), {"page": self.page.pk})
        assert resp.status_code == 200
        content = resp.content.decode()
        assert "webinar" in content.lower()

        # Apply suggestion
        apply_url = reverse("accounts:apply_rejection_suggestion")
        apply_resp = self.client.post(apply_url, {"page_id": self.page.pk, "keyword": "webinar"})
        assert apply_resp.status_code == 302

        # Verify page-scoped RoutingRule created
        rule = RoutingRule.objects.filter(page=self.page, name="Exclude 'webinar'").first()
        assert rule is not None
        assert rule.enabled is True
        assert rule.conditions == {"exclude_keywords": ["webinar"]}

        # Verify SettingsVersion created
        version = SettingsVersion.objects.filter(model="RoutingRule", object_id=str(rule.pk)).first()
        assert version is not None
        assert version.changed_by == self.approver

    def test_post_detail_diff_edit_and_comments(self):
        """Post detail shows diff, allows content edits that reset approvals, and accepts comments."""
        self.client.force_login(self.approver)
        detail_url = reverse("accounts:post_detail", kwargs={"post_id": self.post.pk})

        resp = self.client.get(detail_url)
        assert resp.status_code == 200
        content = resp.content.decode()
        # Old Venue in snapshot vs Tech Park in event -> diff detected
        assert "Old Venue" in content
        assert "Tech Park" in content

        # Add comment
        comment_resp = self.client.post(detail_url, {"action": "comment", "body": "Needs new image crop"})
        assert comment_resp.status_code == 302
        assert PostComment.objects.filter(post=self.post, body="Needs new image crop").exists()

        # Edit post
        edit_resp = self.client.post(detail_url, {"action": "edit", "caption": "Updated caption via editor", "alt_text": "Updated alt"})
        assert edit_resp.status_code == 302
        self.post.refresh_from_db()
        assert self.post.caption == "Updated caption via editor"
