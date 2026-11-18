"""Post expiry job for Spec 006: automatically expires posts past event start or lead window."""

import logging

from django.db import transaction
from django.utils import timezone

from accounts.services import audit
from lumacrawl.models import Post
from lumacrawl.post_state import transition

logger = logging.getLogger(__name__)


def expire_stale_posts(*, now=None, actor=None) -> list[Post]:
    """Transition Draft and In review posts whose event has started to Expired."""
    if now is None:
        now = timezone.now()

    stale_posts = (
        Post.objects.filter(
            state__in=[Post.STATE_DRAFT, Post.STATE_IN_REVIEW],
            event__isnull=False,
            event__start_at__lte=now,
        )
        .select_related("event", "page")
        .order_by("pk")
    )

    expired = []
    for post in stale_posts:
        with transaction.atomic():
            locked = Post.objects.select_for_update().get(pk=post.pk)
            if locked.state not in [Post.STATE_DRAFT, Post.STATE_IN_REVIEW]:
                continue
            transition(
                locked,
                Post.STATE_EXPIRED,
                actor=actor,
                reason="Event start time has passed.",
            )
            audit(
                action="post.expired",
                actor=actor,
                target=locked,
                page=locked.page,
                metadata={"event_id": locked.event_id, "start_at": locked.event.start_at.isoformat() if locked.event and locked.event.start_at else None},
            )
            expired.append(locked)

    return expired
