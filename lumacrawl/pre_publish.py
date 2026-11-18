"""Pre-publish checks and event drift detection for Spec 006."""

from django.contrib.auth import get_user_model

from accounts.models import PageMembership
from lumacrawl.models import Notification, Post
from lumacrawl.post_state import transition

User = get_user_model()


def run_pre_publish_check(post: Post) -> tuple[bool, str]:
    """Run safety and consistency checks before publishing a post.

    Checks:
    1. Event exists and is not marked removed/cancelled.
    2. Hosts have not opted out or been excluded.
    3. Event title, date, venue, and status match the snapshot at approval.
    4. Image is set and reachable.
    5. Token and Meta allowances (stubbed for Spec 008).

    Returns (True, "") on success or (False, reason) on failure.
    """
    event = post.event
    if event is None and not post.is_roundup and not post.legacy:
        return False, "Event is missing or unlinked."

    if event:
        # 1. Event removal check
        if getattr(event, "is_removed", False):
            return False, "Event has been cancelled or removed."

        # 2. Host opt-out / exclusion check
        for eh in event.event_hosts.select_related("host").all():
            host = eh.host
            if host and (host.opted_out or host.excluded):
                return False, f"Host '{host.name or host.luma_id}' has opted out or been excluded."

        if event.calendar and (event.calendar.opted_out or event.calendar.excluded):
            return False, f"Calendar host '{event.calendar.name}' has opted out or been excluded."

        # 3. Drift check against approved event snapshot
        snap = post.event_snapshot or {}
        if snap:
            snap_name = snap.get("name")
            if snap_name and snap_name.strip() != (event.name or "").strip():
                return False, f"Event title changed from '{snap_name}' to '{event.name}'."

            snap_start = snap.get("start_at")
            if snap_start:
                ev_start = event.start_at.isoformat() if event.start_at else ""
                if str(snap_start) != str(event.start_at) and str(snap_start) != ev_start:
                    return False, f"Event start time changed from '{snap_start}' to '{ev_start}'."

            snap_venue = snap.get("venue") or snap.get("venue_name")
            if snap_venue and snap_venue.strip() != (event.venue_name or "").strip():
                return False, f"Event venue changed from '{snap_venue}' to '{event.venue_name}'."

            snap_visibility = snap.get("status") or snap.get("visibility")
            if snap_visibility and snap_visibility != event.visibility:
                return False, f"Event status/visibility changed from '{snap_visibility}' to '{event.visibility}'."

    # 4. Image check
    if not post.image_url and not post.legacy:
        return False, "Post image is missing."

    # 5. Token and Meta allowance checks (stubbed for Spec 008)
    # Both are considered satisfied in Practice mode.

    return True, ""


def handle_event_drift(event, actor=None) -> list[Post]:
    """Detect event drift on crawl update and move unpublished posts to Held.

    Notifies page approvers and page managers.
    """
    unpublished_states = [Post.STATE_APPROVED, Post.STATE_SCHEDULED, Post.STATE_IN_REVIEW]
    posts = Post.objects.filter(event=event, state__in=unpublished_states).select_related("page")
    held_posts = []

    for post in posts:
        snap = post.event_snapshot or {}
        drift_reasons = []

        if getattr(event, "is_removed", False):
            drift_reasons.append("event was cancelled/removed")

        if snap:
            snap_name = snap.get("name")
            if snap_name and snap_name.strip() != (event.name or "").strip():
                drift_reasons.append(f"title changed ('{snap_name}' -> '{event.name}')")

            snap_start = snap.get("start_at")
            if snap_start:
                ev_start = event.start_at.isoformat() if event.start_at else ""
                if str(snap_start) != str(event.start_at) and str(snap_start) != ev_start:
                    drift_reasons.append(f"date changed ('{snap_start}' -> '{ev_start}')")

            snap_venue = snap.get("venue") or snap.get("venue_name")
            if snap_venue and snap_venue.strip() != (event.venue_name or "").strip():
                drift_reasons.append(f"venue changed ('{snap_venue}' -> '{event.venue_name}')")

            snap_vis = snap.get("status") or snap.get("visibility")
            if snap_vis and snap_vis != event.visibility:
                drift_reasons.append(f"visibility changed ('{snap_vis}' -> '{event.visibility}')")

        if drift_reasons:
            reason = "Event drift detected on re-crawl: " + "; ".join(drift_reasons)
            transition(post, Post.STATE_HELD, actor=actor, reason=reason)
            held_posts.append(post)

            # Notify page approvers and page managers
            recipients = User.objects.filter(
                page_memberships__page=post.page,
                page_memberships__role__in=[
                    PageMembership.ROLE_APPROVER,
                    PageMembership.ROLE_PAGE_MANAGER,
                ],
                is_active=True,
            ).distinct()

            for recipient in recipients:
                Notification.objects.create(
                    recipient=recipient,
                    kind=Notification.KIND_HELD,
                    page=post.page,
                    post=post,
                    body=f"Post for '{event.name}' moved to Held due to drift: {'; '.join(drift_reasons)}",
                )

    return held_posts
