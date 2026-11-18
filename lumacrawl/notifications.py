"""Notification services for Spec 006: daily digest and immediate Held/Failed alerts."""

import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.utils import timezone

from accounts.models import PageMembership
from lumacrawl.models import Notification, Post

logger = logging.getLogger(__name__)
User = get_user_model()


def send_daily_digest(now=None) -> int:
    """Send daily review queue digest (at 09:00 IST) to page approvers only.

    Creates in-app notifications and sends summary emails.
    """
    if now is None:
        now = timezone.now()

    # Find users who are approvers on at least one page
    approver_memberships = PageMembership.objects.filter(
        role=PageMembership.ROLE_APPROVER,
        user__is_active=True,
    ).select_related("user", "page")

    user_pages = {}
    for m in approver_memberships:
        user_pages.setdefault(m.user, []).append(m.page)

    notified_count = 0

    for user, pages in user_pages.items():
        pending_posts = Post.objects.filter(
            page__in=pages,
            state__in=[Post.STATE_DRAFT, Post.STATE_IN_REVIEW],
        ).count()

        if pending_posts == 0:
            continue

        body = (
            f"Daily Review Digest: You have {pending_posts} post(s) waiting for review "
            f"across {len(pages)} page(s)."
        )

        Notification.objects.create(
            recipient=user,
            kind=Notification.KIND_DIGEST,
            body=body,
        )

        # Send email (uses configured Django EMAIL_BACKEND)
        try:
            send_mail(
                subject="Daily Review Digest — Posts Waiting for Review",
                message=body,
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@platform.local"),
                recipient_list=[user.email] if user.email else [],
                fail_silently=True,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to send daily digest email to %s: %s", user.username, exc)

        notified_count += 1

    return notified_count


def notify_held_or_failed_post(post: Post, kind: str, reason: str = ""):
    """Send immediate in-app and email notice to page approvers and page managers."""
    if kind not in [Notification.KIND_HELD, Notification.KIND_FAILED]:
        return

    recipients = User.objects.filter(
        page_memberships__page=post.page,
        page_memberships__role__in=[
            PageMembership.ROLE_APPROVER,
            PageMembership.ROLE_PAGE_MANAGER,
        ],
        is_active=True,
    ).distinct()

    subject = f"Alert: Post moved to {kind.capitalize()} on {post.page.name}"
    body = f"Post '{post}' transitioned to {kind.upper()}.\nReason: {reason or 'No reason specified.'}"

    for recipient in recipients:
        Notification.objects.create(
            recipient=recipient,
            kind=kind,
            page=post.page,
            post=post,
            body=body,
        )
        try:
            send_mail(
                subject=subject,
                message=body,
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@platform.local"),
                recipient_list=[recipient.email] if recipient.email else [],
                fail_silently=True,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to send %s alert email to %s: %s", kind, recipient.username, exc)
