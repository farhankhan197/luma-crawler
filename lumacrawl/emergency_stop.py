"""Emergency stop service for Spec 006: global and page-scoped publishing halts."""

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from accounts.models import PageMembership
from accounts.permissions import ROLE_ADMIN, can
from accounts.services import audit
from lumacrawl.models import EmergencyStop, Notification
from lumacrawl.post_scheduler import hold_expired_scheduled_posts


def is_emergency_stop_active(page=None):
    """Return whether a global or page-scoped emergency stop is currently active."""
    # Global stop check
    if EmergencyStop.objects.filter(scope=EmergencyStop.SCOPE_GLOBAL, cleared_at__isnull=True).exists():
        return True
    # Page stop check
    if page is not None:
        return EmergencyStop.objects.filter(
            scope=EmergencyStop.SCOPE_PAGE, page=page, cleared_at__isnull=True
        ).exists()
    return False


def get_active_emergency_stop(page=None):
    """Return the active EmergencyStop object applying to this scope, if any."""
    global_stop = EmergencyStop.objects.filter(
        scope=EmergencyStop.SCOPE_GLOBAL, cleared_at__isnull=True
    ).first()
    if global_stop:
        return global_stop
    if page is not None:
        return EmergencyStop.objects.filter(
            scope=EmergencyStop.SCOPE_PAGE, page=page, cleared_at__isnull=True
        ).first()
    return None


@transaction.atomic
def activate_emergency_stop(scope, *, page=None, actor, reason=""):
    """Activate an emergency stop (global or page-scoped). Leaves posts in Scheduled state."""
    if scope == EmergencyStop.SCOPE_GLOBAL:
        if not (actor.is_superuser or actor.groups.filter(name=ROLE_ADMIN).exists()):
            raise PermissionDenied("Only Admin can activate a global emergency stop.")
        page = None
    elif scope == EmergencyStop.SCOPE_PAGE:
        if not page:
            raise ValueError("Page is required for a page-scoped emergency stop.")
        if not can(actor, "manage_scheduled_posts", page):
            raise PermissionDenied(f"User '{actor}' cannot manage scheduled posts on page '{page.name}'.")
    else:
        raise ValueError(f"Invalid emergency stop scope: '{scope}'.")

    # If already active, return existing
    existing = get_active_emergency_stop(page=page)
    if existing and existing.scope == scope and (scope == EmergencyStop.SCOPE_GLOBAL or existing.page_id == getattr(page, "pk", None)):
        return existing

    stop = EmergencyStop.objects.create(
        scope=scope,
        page=page,
        activated_by=actor,
        reason=reason.strip(),
    )

    audit(
        action="emergency_stop.activated",
        actor=actor,
        target=stop,
        page=page,
        metadata={"scope": scope, "reason": reason.strip()},
    )

    # Notify admins and page managers
    recipients = set()
    from django.contrib.auth.models import User
    admin_users = User.objects.filter(groups__name=ROLE_ADMIN, is_active=True)
    recipients.update(admin_users)

    if page:
        page_managers = User.objects.filter(
            page_memberships__page=page,
            page_memberships__role=PageMembership.ROLE_PAGE_MANAGER,
            is_active=True,
        )
        recipients.update(page_managers)

    for r in recipients:
        Notification.objects.create(
            recipient=r,
            kind=Notification.KIND_EMERGENCY_STOP,
            page=page,
            body=f"Emergency stop ({scope}) activated by {actor.username}. Reason: {reason or 'None provided'}",
        )

    return stop


@transaction.atomic
def clear_emergency_stop(stop, *, actor):
    """Clear an emergency stop. Any scheduled post whose time has passed moves to Held."""
    if stop.cleared_at is not None:
        return stop

    # Check permission
    is_admin = actor.is_superuser or actor.groups.filter(name=ROLE_ADMIN).exists()
    if stop.scope == EmergencyStop.SCOPE_GLOBAL:
        if not is_admin:
            raise PermissionDenied("Only Admin can clear a global emergency stop.")
    elif stop.scope == EmergencyStop.SCOPE_PAGE:
        # If a global stop is active, page stop clear is blocked/overridden
        global_active = EmergencyStop.objects.filter(
            scope=EmergencyStop.SCOPE_GLOBAL, cleared_at__isnull=True
        ).exists()
        if global_active:
            raise PermissionDenied("Cannot clear page stop while a global emergency stop is active.")
        if not (is_admin or can(actor, "manage_scheduled_posts", stop.page)):
            raise PermissionDenied(f"User '{actor}' cannot clear page emergency stop.")

    stop.cleared_by = actor
    stop.cleared_at = timezone.now()
    stop.save()

    audit(
        action="emergency_stop.cleared",
        actor=actor,
        target=stop,
        page=stop.page,
        metadata={"scope": stop.scope},
    )

    # When cleared, any post whose time has passed goes to Held, NOT published!
    hold_expired_scheduled_posts(
        page=stop.page,
        actor=actor,
        reason="Scheduled time passed during emergency stop.",
    )

    return stop
