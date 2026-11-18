"""Post scheduler for Spec 006: slot placement, constraints, manual overrides, and re-planning."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from accounts.services import audit
from lumacrawl.models import Post
from lumacrawl.post_state import transition


class SchedulingError(ValueError):
    """Raised when a post cannot be scheduled due to a hard constraint."""


class SchedulingWarning(ValueError):
    """Raised when scheduling violates a soft constraint (window or min-gap) without confirmation."""


DEFAULT_WINDOWS = [("10:00", "13:00"), ("18:00", "21:00")]


def get_page_timezone(page):
    tz_name = getattr(page, "timezone", "Asia/Kolkata") or "Asia/Kolkata"
    try:
        return ZoneInfo(tz_name)
    except (KeyError, ValueError):
        return ZoneInfo("Asia/Kolkata")


def _parse_time_str(val):
    if isinstance(val, time):
        return val
    parts = val.split(":")
    return time(int(parts[0]), int(parts[1]))


def is_in_page_windows(page, dt):
    """Check if datetime dt falls within page's allowed scheduling windows."""
    tz = get_page_timezone(page)
    local_dt = dt.astimezone(tz)
    day_name = local_dt.strftime("%A").lower()

    windows = page.windows or {}
    day_windows = windows.get(day_name, windows.get("default", DEFAULT_WINDOWS))
    if not day_windows:
        day_windows = DEFAULT_WINDOWS

    local_time = local_dt.time()
    for start_w, end_w in day_windows:
        start_t = _parse_time_str(start_w)
        end_t = _parse_time_str(end_w)
        if start_t <= local_time <= end_t:
            return True
    return False


def get_daily_post_count(page, dt, exclude_post_id=None):
    """Count how many posts are scheduled on the page on the local day of dt."""
    tz = get_page_timezone(page)
    local_dt = dt.astimezone(tz)
    start_of_day = datetime(local_dt.year, local_dt.month, local_dt.day, 0, 0, 0, tzinfo=tz)
    end_of_day = start_of_day + timedelta(days=1)

    qs = Post.objects.filter(
        page=page,
        state=Post.STATE_SCHEDULED,
        scheduled_for__gte=start_of_day,
        scheduled_for__lt=end_of_day,
    )
    if exclude_post_id:
        qs = qs.exclude(pk=exclude_post_id)
    return qs.count()


def violates_minimum_gap(page, dt, exclude_post_id=None):
    """Return whether dt is within page.min_gap_minutes of any existing scheduled post."""
    gap_delta = timedelta(minutes=page.min_gap_minutes or 180)
    qs = Post.objects.filter(
        page=page,
        state=Post.STATE_SCHEDULED,
        scheduled_for__gte=dt - gap_delta,
        scheduled_for__lte=dt + gap_delta,
    )
    if exclude_post_id:
        qs = qs.exclude(pk=exclude_post_id)
    return qs.exists()


def find_next_available_slot(page, *, after_dt=None, before_dt=None, exclude_post_id=None):
    """Find the earliest valid time slot within page windows, respecting cap and min gap."""
    tz = get_page_timezone(page)
    now = timezone.now().astimezone(tz)
    cursor = (after_dt.astimezone(tz) if after_dt else now) + timedelta(minutes=15)
    
    # Align cursor to next 15-minute boundary
    discard = timedelta(minutes=cursor.minute % 15, seconds=cursor.second, microseconds=cursor.microsecond)
    cursor = cursor - discard + timedelta(minutes=15)

    max_search_days = page.lead_max_days or 45
    limit_dt = before_dt.astimezone(tz) if before_dt else now + timedelta(days=max_search_days)

    while cursor < limit_dt:
        if (
            is_in_page_windows(page, cursor)
            and get_daily_post_count(page, cursor, exclude_post_id=exclude_post_id) < page.daily_cap
            and not violates_minimum_gap(page, cursor, exclude_post_id=exclude_post_id)
        ):
            return cursor
        cursor += timedelta(minutes=15)

    return None


@transaction.atomic
def schedule_post(post, *, actor, manual_time=None, confirm_warning=False):
    """Schedule an approved post into a valid slot, enforcing hard and soft constraints."""
    if post.state not in [Post.STATE_APPROVED, Post.STATE_SCHEDULED]:
        raise SchedulingError(
            f"Post #{post.pk} is in state '{post.state}', must be 'approved' or 'scheduled' to schedule."
        )

    page = post.page
    now = timezone.now()

    # Determine slot
    if manual_time:
        slot = manual_time if timezone.is_aware(manual_time) else timezone.make_aware(manual_time, get_page_timezone(page))
    else:
        event_start = post.event.start_at if post.event else None
        slot = find_next_available_slot(page, after_dt=now, before_dt=event_start, exclude_post_id=post.pk)
        if not slot:
            raise SchedulingError("No available scheduling slot found within page windows before event start.")

    # HARD CONSTRAINT 1: Never after event starts
    if post.event and post.event.start_at and slot >= post.event.start_at:
        raise SchedulingError(
            f"Cannot schedule post after event starts (slot: {slot}, event start: {post.event.start_at})."
        )

    # HARD CONSTRAINT 2: Never over daily cap
    daily_count = get_daily_post_count(page, slot, exclude_post_id=post.pk)
    if daily_count >= page.daily_cap:
        raise SchedulingError(
            f"Daily cap reached ({daily_count}/{page.daily_cap}) for {slot.date()} on page '{page.name}'."
        )

    # SOFT CONSTRAINTS: Outside window or inside minimum gap
    warnings = []
    if not is_in_page_windows(page, slot):
        warnings.append("Scheduled time is outside the page's designated publishing windows.")
    if violates_minimum_gap(page, slot, exclude_post_id=post.pk):
        warnings.append(f"Scheduled time violates the minimum gap of {page.min_gap_minutes} minutes between posts.")

    if warnings and not confirm_warning:
        raise SchedulingWarning(" ; ".join(warnings))

    # Apply schedule
    post.scheduled_for = slot
    if post.state == Post.STATE_APPROVED:
        transition(
            post,
            Post.STATE_SCHEDULED,
            actor=actor,
            reason="Scheduled",
            metadata={
                "scheduled_for": slot.isoformat(),
                "manual": manual_time is not None,
                "confirmed_warnings": warnings if warnings else [],
            },
        )
    else:
        post.save(update_fields=["scheduled_for", "updated_at"])
        audit(
            action="post.rescheduled",
            actor=actor,
            target=post,
            page=page,
            metadata={
                "scheduled_for": slot.isoformat(),
                "manual": manual_time is not None,
                "confirmed_warnings": warnings if warnings else [],
            },
        )

    if warnings:
        audit(
            action="post.scheduled_warning_override",
            actor=actor,
            target=post,
            page=page,
            metadata={"warnings": warnings, "scheduled_for": slot.isoformat()},
        )

    return post


@transaction.atomic
def replan_page(page, *, actor=None):
    """Re-evaluate and re-plan all upcoming scheduled posts on a page after settings changes."""
    now = timezone.now()
    scheduled_posts = list(
        Post.objects.filter(page=page, state=Post.STATE_SCHEDULED, scheduled_for__gt=now).order_by("scheduled_for")
    )

    reこと_count = 0
    for post in scheduled_posts:
        # Check if current scheduled_for still satisfies constraints
        current_time = post.scheduled_for
        needs_replan = False

        if post.event and post.event.start_at and current_time >= post.event.start_at or not is_in_page_windows(page, current_time) or get_daily_post_count(page, current_time, exclude_post_id=post.pk) > page.daily_cap or violates_minimum_gap(page, current_time, exclude_post_id=post.pk):
            needs_replan = True

        if needs_replan:
            event_start = post.event.start_at if post.event else None
            new_slot = find_next_available_slot(page, after_dt=now, before_dt=event_start, exclude_post_id=post.pk)
            if new_slot:
                post.scheduled_for = new_slot
                post.save(update_fields=["scheduled_for"])
                audit(
                    action="post.replanned",
                    actor=actor,
                    target=post,
                    page=page,
                    metadata={"old_slot": current_time.isoformat(), "new_slot": new_slot.isoformat()},
                )
                reこと_count += 1
            else:
                # Could not find valid slot before event start -> Hold post
                transition(
                    post,
                    Post.STATE_HELD,
                    actor=actor,
                    reason="Could not re-plan post within page constraints before event starts.",
                )

    return reこと_count


def hold_expired_scheduled_posts(page=None, *, actor=None, reason="Scheduled time passed before publication"):
    """Move any scheduled posts whose scheduled_for has passed into STATE_HELD."""
    now = timezone.now()
    qs = Post.objects.filter(state=Post.STATE_SCHEDULED, scheduled_for__lte=now)
    if page is not None:
        qs = qs.filter(page=page)

    held_posts = []
    for post in qs:
        transition(post, Post.STATE_HELD, actor=actor, reason=reason)
        held_posts.append(post)
    return held_posts
