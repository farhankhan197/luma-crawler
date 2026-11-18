"""State machine for Post lifecycle in Spec 006."""

from accounts.services import audit
from lumacrawl.models import Post


class TransitionError(ValueError):
    """Raised when an invalid state transition is attempted."""


ALLOWED_TRANSITIONS = {
    (Post.STATE_DRAFT, Post.STATE_IN_REVIEW): "Submit draft for review",
    (Post.STATE_DRAFT, Post.STATE_EXPIRED): "Event started before publication",
    (Post.STATE_IN_REVIEW, Post.STATE_APPROVED): "Approvals satisfied",
    (Post.STATE_IN_REVIEW, Post.STATE_REJECTED): "Post rejected by reviewer",
    (Post.STATE_IN_REVIEW, Post.STATE_DRAFT): "Return post to draft",
    (Post.STATE_IN_REVIEW, Post.STATE_EXPIRED): "Event started while in review",
    (Post.STATE_APPROVED, Post.STATE_SCHEDULED): "Scheduled into publication slot",
    (Post.STATE_APPROVED, Post.STATE_IN_REVIEW): "Edit reset approval or unapproved",
    (Post.STATE_APPROVED, Post.STATE_REJECTED): "Post rejected by reviewer",
    (Post.STATE_APPROVED, Post.STATE_DRAFT): "Return post to draft",
    (Post.STATE_SCHEDULED, Post.STATE_HELD): "Pre-publish check hold or emergency stop",
    (Post.STATE_SCHEDULED, Post.STATE_PRACTICE_PUBLISHED): "Practice publisher published",
    (Post.STATE_SCHEDULED, Post.STATE_IN_REVIEW): "Edit or rescheduling requeued post",
    (Post.STATE_SCHEDULED, Post.STATE_REJECTED): "Post rejected by reviewer",
    (Post.STATE_HELD, Post.STATE_IN_REVIEW): "Held post requeued for review",
    (Post.STATE_HELD, Post.STATE_DRAFT): "Held post reopened to draft",
    (Post.STATE_HELD, Post.STATE_REJECTED): "Held post rejected",
    (Post.STATE_REJECTED, Post.STATE_DRAFT): "Reopen rejected post to draft",
    (Post.STATE_FAILED, Post.STATE_DRAFT): "Retry failed post to draft",
    (Post.STATE_FAILED, Post.STATE_IN_REVIEW): "Retry failed post to review",
}


def can_transition(from_state, to_state):
    """Return whether a transition from from_state to to_state is allowed."""
    return (from_state, to_state) in ALLOWED_TRANSITIONS


def transition(post, to_state, *, actor=None, reason="", metadata=None):
    """Execute a guarded state transition on a Post with audit logging."""
    from_state = post.state

    if not can_transition(from_state, to_state):
        raise TransitionError(
            f"Cannot transition post #{post.pk} from '{from_state}' to '{to_state}'."
        )

    reason_str = (reason or "").strip()

    if to_state == Post.STATE_REJECTED and not reason_str:
        raise TransitionError("Rejecting a post requires a reason.")

    if to_state == Post.STATE_HELD and not reason_str:
        raise TransitionError("Holding a post requires a reason.")

    post.state = to_state

    if to_state == Post.STATE_REJECTED:
        post.reject_reason = reason_str
    elif to_state == Post.STATE_HELD:
        post.held_reason = reason_str
    elif to_state in (Post.STATE_DRAFT, Post.STATE_IN_REVIEW):
        if from_state == Post.STATE_REJECTED:
            # Reopening clears active reject reason
            post.reject_reason = ""
        elif from_state == Post.STATE_HELD:
            post.held_reason = ""

    post.save()

    # Audit logging
    action = "post.rejected" if to_state == Post.STATE_REJECTED else "post.state_changed"
    audit_meta = {
        "from_state": from_state,
        "to_state": to_state,
        "reason": reason_str,
    }
    if metadata:
        audit_meta.update(metadata)

    audit(
        action=action,
        actor=actor,
        target=post,
        page=post.page,
        metadata=audit_meta,
    )

    return post
