"""Practice publisher for Spec 006: records publishing payloads with zero network calls."""

import logging

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from accounts.models import PageMembership
from accounts.services import audit
from lumacrawl.emergency_stop import is_emergency_stop_active
from lumacrawl.models import Notification, Post, PracticePublishLog
from lumacrawl.post_state import transition
from lumacrawl.pre_publish import run_pre_publish_check

logger = logging.getLogger(__name__)
User = get_user_model()


def publish_due_posts(*, now=None, actor=None) -> list[Post]:
    """Find scheduled posts that are due, run pre-publish check, and record practice logs.

    Strictly offline: makes no HTTP or external network requests.
    Idempotent: running repeatedly on the same due post produces exactly one log entry.
    """
    if now is None:
        now = timezone.now()

    # Check global emergency stop
    if is_emergency_stop_active():
        logger.info("Global emergency stop is active. Publisher skipping all posts.")
        return []

    due_posts = (
        Post.objects.filter(state=Post.STATE_SCHEDULED, scheduled_for__lte=now)
        .select_related("page", "event")
        .order_by("scheduled_for", "pk")
    )

    published = []

    for post in due_posts:
        with transaction.atomic():
            # Refresh lock
            locked_post = Post.objects.select_for_update().get(pk=post.pk)
            if locked_post.state != Post.STATE_SCHEDULED:
                continue

            # Check page emergency stop
            if is_emergency_stop_active(page=locked_post.page):
                logger.info("Emergency stop active on page %s. Skipping post %s.", locked_post.page, locked_post.pk)
                continue

            # Idempotence: check if already logged
            if PracticePublishLog.objects.filter(post=locked_post).exists():
                transition(
                    locked_post,
                    Post.STATE_PRACTICE_PUBLISHED,
                    actor=actor,
                    reason="Already practice published in prior run",
                )
                continue

            # Run pre-publish check
            ok, check_reason = run_pre_publish_check(locked_post)
            if not ok:
                transition(
                    locked_post,
                    Post.STATE_HELD,
                    actor=actor,
                    reason=f"Pre-publish check failed: {check_reason}",
                )
                # Notify page approvers and page managers
                recipients = User.objects.filter(
                    page_memberships__page=locked_post.page,
                    page_memberships__role__in=[
                        PageMembership.ROLE_APPROVER,
                        PageMembership.ROLE_PAGE_MANAGER,
                    ],
                    is_active=True,
                ).distinct()
                for r in recipients:
                    Notification.objects.create(
                        recipient=r,
                        kind=Notification.KIND_HELD,
                        page=locked_post.page,
                        post=locked_post,
                        body=f"Post '{locked_post}' failed pre-publish check and was held: {check_reason}",
                    )
                continue

            # Build would-be payload for Practice publishing
            payload = {
                "page_id": locked_post.page_id,
                "page_name": locked_post.page.name,
                "ig_user_id": getattr(locked_post.page, "ig_user_id", "") or locked_post.page.slug,
                "image_url": locked_post.image_url,
                "caption": locked_post.caption,
                "alt_text": locked_post.alt_text,
                "scheduled_for": locked_post.scheduled_for.isoformat() if locked_post.scheduled_for else None,
                "event_id": locked_post.event_id,
                "is_practice": True,
            }

            PracticePublishLog.objects.create(
                post=locked_post,
                payload=payload,
            )

            transition(
                locked_post,
                Post.STATE_PRACTICE_PUBLISHED,
                actor=actor,
                reason="Practice publish recorded",
            )

            audit(
                action="post.practice_published",
                actor=actor,
                target=locked_post,
                page=locked_post.page,
                metadata={"payload": payload},
            )

            published.append(locked_post)

    return published
