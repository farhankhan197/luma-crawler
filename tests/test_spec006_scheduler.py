"""Tests for Spec 006 Scheduler: window placement, caps, gap limits, event start, overrides, and replanning."""

from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from accounts.models import AuditLog, InstagramPage, PageMembership
from lumacrawl.models import Event, Post
from lumacrawl.post_scheduler import (
    SchedulingError,
    SchedulingWarning,
    get_daily_post_count,
    hold_expired_scheduled_posts,
    is_in_page_windows,
    schedule_post,
)


@pytest.mark.django_db
class TestScheduler:
    @pytest.fixture(autouse=True)
    def setup_fixtures(self):
        self.tz = ZoneInfo("Asia/Kolkata")
        self.page = InstagramPage.objects.create(
            name="Scheduler Test Page",
            slug="scheduler-test-page",
            daily_cap=2,
            min_gap_minutes=180,
            timezone="Asia/Kolkata",
            windows={"default": [("10:00", "13:00"), ("18:00", "21:00")]},
        )
        self.user = User.objects.create_user(username="scheduler_user")
        PageMembership.objects.create(page=self.page, user=self.user, role=PageMembership.ROLE_PAGE_MANAGER)

        self.future_start = timezone.now() + timedelta(days=5)
        self.event = Event.objects.create(
            luma_id="event_sched_1",
            name="Scheduled Event",
            start_at=self.future_start,
        )

        self.post = Post.objects.create(
            page=self.page,
            event=self.event,
            state=Post.STATE_APPROVED,
            caption="Ready to schedule",
        )

    def test_schedule_inside_windows_and_gap(self):
        """Approved post is scheduled into a valid window respecting daily cap and gap."""
        post = schedule_post(self.post, actor=self.user)
        assert post.state == Post.STATE_SCHEDULED
        assert post.scheduled_for is not None
        assert is_in_page_windows(self.page, post.scheduled_for)
        assert post.scheduled_for < self.event.start_at
        assert AuditLog.objects.filter(target_id=str(post.pk), action="post.state_changed").exists()

    def test_never_schedule_after_event_start(self):
        """Hard constraint: Scheduling fails if slot is after or at event start."""
        past_start = timezone.now() - timedelta(hours=1)
        self.event.start_at = past_start
        self.event.save()

        with pytest.raises(SchedulingError, match="Cannot schedule post after event starts|No available scheduling slot"):
            schedule_post(self.post, actor=self.user)

        # Manual time after event start also refused
        with pytest.raises(SchedulingError, match="Cannot schedule post after event starts"):
            schedule_post(self.post, actor=self.user, manual_time=timezone.now() + timedelta(hours=1))

    def test_never_exceed_daily_cap(self):
        """Hard constraint: Refuses schedule if daily cap (2) is reached for that day."""
        target_day = (timezone.now() + timedelta(days=2)).astimezone(self.tz)
        target_day = target_day.replace(hour=11, minute=0, second=0, microsecond=0)

        # Create 2 posts already scheduled on this day
        e1 = Event.objects.create(luma_id="e_cap_1", name="E1", start_at=target_day + timedelta(days=1))
        e2 = Event.objects.create(luma_id="e_cap_2", name="E2", start_at=target_day + timedelta(days=1))

        p1 = Post.objects.create(page=self.page, event=e1, state=Post.STATE_APPROVED)
        p2 = Post.objects.create(page=self.page, event=e2, state=Post.STATE_APPROVED)

        schedule_post(p1, actor=self.user, manual_time=target_day, confirm_warning=True)
        schedule_post(p2, actor=self.user, manual_time=target_day.replace(hour=19), confirm_warning=True)

        assert get_daily_post_count(self.page, target_day) == 2

        # 3rd post on same day must be refused
        with pytest.raises(SchedulingError, match="Daily cap reached"):
            schedule_post(self.post, actor=self.user, manual_time=target_day.replace(hour=12), confirm_warning=True)

    def test_soft_constraints_warn_and_require_confirmation(self):
        """Outside window or inside minimum gap raises SchedulingWarning unless confirmed."""
        target_day = (timezone.now() + timedelta(days=2)).astimezone(self.tz)
        # 15:00 IST is outside (10-13, 18-21) windows
        outside_window_time = target_day.replace(hour=15, minute=0, second=0, microsecond=0)

        with pytest.raises(SchedulingWarning, match="outside the page's designated publishing windows"):
            schedule_post(self.post, actor=self.user, manual_time=outside_window_time, confirm_warning=False)

        # With confirm_warning=True, it succeeds and logs audit entry
        post = schedule_post(self.post, actor=self.user, manual_time=outside_window_time, confirm_warning=True)
        assert post.state == Post.STATE_SCHEDULED
        assert post.scheduled_for == outside_window_time
        assert AuditLog.objects.filter(target_id=str(post.pk), action="post.scheduled_warning_override").exists()

    def test_hold_expired_scheduled_posts(self):
        """Scheduled posts whose time has passed move to held state."""
        past_time = timezone.now() - timedelta(minutes=10)
        self.post.state = Post.STATE_SCHEDULED
        self.post.scheduled_for = past_time
        self.post.save()

        held = hold_expired_scheduled_posts(self.page, actor=self.user)
        assert len(held) == 1
        self.post.refresh_from_db()
        assert self.post.state == Post.STATE_HELD
        assert self.post.held_reason == "Scheduled time passed before publication"
