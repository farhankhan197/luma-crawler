"""Exhaustive tests for Spec 006 post state machine covering all 81 transition pairs."""

import pytest
from django.contrib.auth.models import User

from accounts.models import AuditLog, InstagramPage
from lumacrawl.models import Post
from lumacrawl.post_state import (
    ALLOWED_TRANSITIONS,
    TransitionError,
    can_transition,
    transition,
)

ALL_STATES = [choice[0] for choice in Post.STATE_CHOICES]
ALLOWED_PAIRS = list(ALLOWED_TRANSITIONS.keys())
DISALLOWED_PAIRS = [
    (s1, s2) for s1 in ALL_STATES for s2 in ALL_STATES if (s1, s2) not in ALLOWED_TRANSITIONS
]


class TestDisallowedStateTransitions:
    """Test every disallowed state transition pair (61 pairs) in memory for speed."""

    @pytest.mark.parametrize("from_state,to_state", DISALLOWED_PAIRS)
    def test_disallowed_state_transition(self, from_state, to_state):
        assert can_transition(from_state, to_state) is False
        in_memory_post = Post(pk=999, state=from_state)
        with pytest.raises(TransitionError, match="Cannot transition post"):
            transition(in_memory_post, to_state, reason="Any reason")


@pytest.mark.django_db
class TestAllowedStateTransitions:
    """Test every allowed state transition pair (20 pairs) against the database with audit logs."""

    @pytest.fixture(autouse=True)
    def setup_fixtures(self):
        self.page = InstagramPage.objects.create(name="State Test Page", slug="state-test-page")
        self.user = User.objects.create_user(username="testapprover", password="password123")
        self.post = Post.objects.create(
            page=self.page,
            state=Post.STATE_DRAFT,
            caption="Test Caption",
        )

    @pytest.mark.parametrize("from_state,to_state", ALLOWED_PAIRS)
    def test_allowed_state_transition(self, from_state, to_state):
        assert can_transition(from_state, to_state) is True
        self.post.state = from_state
        self.post.save()

        reason = "A valid test reason" if to_state in (Post.STATE_REJECTED, Post.STATE_HELD) else ""
        res = transition(self.post, to_state, actor=self.user, reason=reason, metadata={"test": True})
        assert res.state == to_state

        expected_action = "post.rejected" if to_state == Post.STATE_REJECTED else "post.state_changed"
        log = AuditLog.objects.filter(
            target_type=self.post._meta.label,
            target_id=str(self.post.pk),
            action=expected_action,
        ).first()
        assert log is not None
        assert log.actor == self.user
        assert log.metadata["from_state"] == from_state
        assert log.metadata["to_state"] == to_state

    def test_rejection_requires_reason(self):
        self.post.state = Post.STATE_IN_REVIEW
        self.post.save()

        with pytest.raises(TransitionError, match="Rejecting a post requires a reason"):
            transition(self.post, Post.STATE_REJECTED, actor=self.user, reason="")

        with pytest.raises(TransitionError, match="Rejecting a post requires a reason"):
            transition(self.post, Post.STATE_REJECTED, actor=self.user, reason="   ")

        transition(self.post, Post.STATE_REJECTED, actor=self.user, reason="Low quality post")
        self.post.refresh_from_db()
        assert self.post.state == Post.STATE_REJECTED
        assert self.post.reject_reason == "Low quality post"

    def test_hold_requires_reason(self):
        self.post.state = Post.STATE_SCHEDULED
        self.post.save()

        with pytest.raises(TransitionError, match="Holding a post requires a reason"):
            transition(self.post, Post.STATE_HELD, actor=self.user, reason="")

        transition(self.post, Post.STATE_HELD, actor=self.user, reason="Event time changed")
        self.post.refresh_from_db()
        assert self.post.state == Post.STATE_HELD
        assert self.post.held_reason == "Event time changed"

    def test_reopen_clears_active_reason(self):
        self.post.state = Post.STATE_IN_REVIEW
        transition(self.post, Post.STATE_REJECTED, actor=self.user, reason="Initial reject")
        self.post.refresh_from_db()
        assert self.post.reject_reason == "Initial reject"

        transition(self.post, Post.STATE_DRAFT, actor=self.user, reason="Reopening for rework")
        self.post.refresh_from_db()
        assert self.post.state == Post.STATE_DRAFT
        assert self.post.reject_reason == ""
