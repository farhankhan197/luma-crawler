"""Approval service for Spec 006: reviews, multi-approvals, rejections, comments, and edits."""

from django.core.exceptions import PermissionDenied
from django.utils import timezone

from accounts.models import AuditLog, PageMembership
from accounts.permissions import can
from accounts.services import audit
from lumacrawl.models import Notification, Post, PostApproval, PostComment
from lumacrawl.post_state import transition

REJECTION_REASONS = {
    "wrong_category": "Wrong category",
    "low_quality": "Low quality",
    "duplicate": "Duplicate",
    "wrong_location": "Wrong location",
    "host_opt_out": "Host asked not to be promoted",
    "other": "Other",
}


def submit_for_review(post, *, actor):
    """Submit a draft post for review."""
    if not can(actor, "edit_drafts", post.page):
        raise PermissionDenied(f"User '{actor}' cannot edit drafts for page '{post.page}'.")

    transition(post, Post.STATE_IN_REVIEW, actor=actor, reason="Submitted for review")
    audit(
        action="post.submitted",
        actor=actor,
        target=post,
        page=post.page,
        metadata={"from_state": Post.STATE_DRAFT, "to_state": Post.STATE_IN_REVIEW},
    )
    return post


def approve(post, *, actor):
    """Approve a post in review, enforcing permissions, editor separation, and approval thresholds."""
    if not can(actor, "approve_posts", post.page):
        raise PermissionDenied(f"User '{actor}' cannot approve posts for page '{post.page}'.")

    if post.state != Post.STATE_IN_REVIEW:
        raise ValueError(f"Post #{post.pk} is in state '{post.state}', expected 'in_review'.")

    # Enforce different-editor rule if enabled
    if post.page.require_different_editor:
        last_edit_log = AuditLog.objects.filter(
            target_type=post._meta.label,
            target_id=str(post.pk),
            action__in=["post.edited", "post.submitted"],
        ).order_by("-created_at").first()

        if not last_edit_log:
            raise PermissionDenied(
                "Different-editor rule: cannot verify editor history (fails closed). Another approver must review after an edit or assignment."
            )

        if last_edit_log.actor_id == actor.pk:
            raise PermissionDenied("Different-editor rule: an editor cannot approve their own changes.")

    # Check if this approver already approved
    if PostApproval.objects.filter(post=post, approver=actor).exists():
        raise ValueError(f"Approver '{actor}' has already approved post #{post.pk}.")

    PostApproval.objects.create(post=post, approver=actor)

    if post.page.require_two_approvals:
        # Check active approvers on page
        active_page_approvers = PageMembership.objects.filter(
            page=post.page,
            role__in=[PageMembership.ROLE_APPROVER, PageMembership.ROLE_PAGE_MANAGER],
            user__is_active=True,
        ).values("user").distinct().count()

        if active_page_approvers < 2:
            Notification.objects.create(
                recipient=actor,
                kind=Notification.KIND_APPROVER_DROP,
                page=post.page,
                post=post,
                body=f"Page '{post.page.name}' has fewer than two active approvers. Two approvals cannot complete.",
            )
            audit(
                action="post.approval_held",
                actor=actor,
                target=post,
                page=post.page,
                metadata={"reason": "Page has fewer than two active approvers."},
            )
            return post

        distinct_approvals = post.approvals.values("approver").distinct().count()
        if distinct_approvals >= 2:
            post.approved_by = actor
            post.approved_at = timezone.now()
            post.save(update_fields=["approved_by", "approved_at"])
            transition(post, Post.STATE_APPROVED, actor=actor, reason="Second approval granted", metadata={"approvals_count": distinct_approvals})
            audit(
                action="post.approved",
                actor=actor,
                target=post,
                page=post.page,
                metadata={"approvals_count": distinct_approvals, "status": "approved"},
            )
        else:
            audit(
                action="post.approved",
                actor=actor,
                target=post,
                page=post.page,
                metadata={"approvals_count": 1, "status": "pending_second_approval"},
            )
    else:
        post.approved_by = actor
        post.approved_at = timezone.now()
        post.save(update_fields=["approved_by", "approved_at"])
        transition(post, Post.STATE_APPROVED, actor=actor, reason="Approval granted", metadata={"approvals_count": 1})
        audit(
            action="post.approved",
            actor=actor,
            target=post,
            page=post.page,
            metadata={"approvals_count": 1, "status": "approved"},
        )

    return post


def reject(post, *, actor, reason_code, reason_text=""):
    """Reject a post with structured reasons; never deletes the Post record."""
    if not can(actor, "approve_posts", post.page):
        raise PermissionDenied(f"User '{actor}' cannot reject posts for page '{post.page}'.")

    if reason_code not in REJECTION_REASONS:
        raise ValueError(f"Invalid rejection reason code: '{reason_code}'. Must be one of {list(REJECTION_REASONS.keys())}.")

    cleaned_text = (reason_text or "").strip()
    if reason_code == "other" and not cleaned_text:
        raise ValueError("Free text explanation is required when selecting 'Other'.")

    reason_label = REJECTION_REASONS[reason_code]
    full_reason = f"{reason_label}: {cleaned_text}" if cleaned_text else reason_label

    transition(
        post,
        Post.STATE_REJECTED,
        actor=actor,
        reason=full_reason,
        metadata={"reason_code": reason_code, "reason_text": cleaned_text},
    )
    return post


def reopen(post, *, actor):
    """Reopen a rejected or held post, resetting approvals and returning to draft."""
    if not (can(actor, "edit_drafts", post.page) or can(actor, "approve_posts", post.page)):
        raise PermissionDenied(f"User '{actor}' cannot reopen posts for page '{post.page}'.")

    post.approvals.all().delete()
    post.approved_by = None
    post.approved_at = None
    post.save(update_fields=["approved_by", "approved_at"])

    transition(post, Post.STATE_DRAFT, actor=actor, reason="Post reopened to draft", metadata={"action": "reopen"})
    audit(
        action="post.reopened",
        actor=actor,
        target=post,
        page=post.page,
        metadata={"to_state": Post.STATE_DRAFT},
    )
    return post


def edit_post(post, *, actor, caption=None, alt_text=None, image_url=None, scheduled_for=None):
    """Edit post content; resets existing approvals and transitions approved/scheduled posts to in_review."""
    if not can(actor, "edit_drafts", post.page):
        raise PermissionDenied(f"User '{actor}' cannot edit drafts for page '{post.page}'.")

    changed = False
    changes = {}

    if caption is not None and caption != post.caption:
        changes["caption"] = {"old": post.caption, "new": caption}
        post.caption = caption
        changed = True

    if alt_text is not None and alt_text != post.alt_text:
        changes["alt_text"] = {"old": post.alt_text, "new": alt_text}
        post.alt_text = alt_text
        changed = True

    if image_url is not None and image_url != post.image_url:
        changes["image_url"] = {"old": post.image_url, "new": image_url}
        post.image_url = image_url
        changed = True

    if scheduled_for is not None and scheduled_for != post.scheduled_for:
        changes["scheduled_for"] = {
            "old": post.scheduled_for.isoformat() if post.scheduled_for else None,
            "new": scheduled_for.isoformat() if scheduled_for else None,
        }
        post.scheduled_for = scheduled_for
        changed = True

    if changed:
        # Edit resets approval
        had_approvals = post.approvals.exists()
        post.approvals.all().delete()
        post.approved_by = None
        post.approved_at = None
        post.save()

        if post.state in (Post.STATE_APPROVED, Post.STATE_SCHEDULED):
            post.scheduled_for = None
            transition(
                post,
                Post.STATE_IN_REVIEW,
                actor=actor,
                reason="Content edit reset approvals",
                metadata={"edit_reset": True},
            )

        audit(
            action="post.edited",
            actor=actor,
            target=post,
            page=post.page,
            metadata={"changes": changes, "approvals_reset": had_approvals},
        )

    return post


def add_comment(post, *, author, body):
    """Add a reviewer comment to a post."""
    if not (can(author, "edit_drafts", post.page) or can(author, "approve_posts", post.page)):
        raise PermissionDenied(f"User '{author}' cannot comment on posts for page '{post.page}'.")

    cleaned_body = (body or "").strip()
    if not cleaned_body:
        raise ValueError("Comment body cannot be blank.")

    comment = PostComment.objects.create(post=post, author=author, body=cleaned_body)
    audit(
        action="post.commented",
        actor=author,
        target=post,
        page=post.page,
        metadata={"comment_id": comment.pk},
    )
    return comment
