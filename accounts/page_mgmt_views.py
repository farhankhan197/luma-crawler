"""Views for Page management: Pages, Overview, Calendar, All posts, Schedule & limits, Team."""

import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.models import InstagramPage, PageMembership
from accounts.permissions import ROLE_ADMIN, can
from accounts.services import audit
from lumacrawl.emergency_stop import (
    activate_emergency_stop,
    clear_emergency_stop,
    get_active_emergency_stop,
    is_emergency_stop_active,
)
from lumacrawl.models import EmergencyStop, Post, SettingsVersion
from lumacrawl.post_scheduler import replan_page, schedule_post

User = get_user_model()


@login_required
def pages_list(request):
    """List all Instagram pages with status badges and post counts."""
    is_admin = request.user.groups.filter(name=ROLE_ADMIN).exists()
    if is_admin:
        pages = InstagramPage.objects.all().order_by("name")
    else:
        pages = InstagramPage.objects.filter(memberships__user=request.user).distinct().order_by("name")

    page_data = []
    for p in pages:
        counts = {
            "draft": p.posts.filter(state=Post.STATE_DRAFT).count(),
            "in_review": p.posts.filter(state=Post.STATE_IN_REVIEW).count(),
            "scheduled": p.posts.filter(state=Post.STATE_SCHEDULED).count(),
            "published": p.posts.filter(state=Post.STATE_PRACTICE_PUBLISHED).count(),
            "held": p.posts.filter(state=Post.STATE_HELD).count(),
        }
        page_data.append({
            "page": p,
            "counts": counts,
            "has_stop": is_emergency_stop_active(page=p),
        })

    return render(
        request,
        "accounts/pages/pages_list.html",
        {
            "pages": page_data,
            "global_stop": is_emergency_stop_active(),
            "is_admin": is_admin,
        },
    )


@login_required
def page_overview(request, slug):
    """Page detail overview with statistics, active rules, emergency stop, and team."""
    page = get_object_or_404(InstagramPage, slug=slug)
    if not (request.user.groups.filter(name=ROLE_ADMIN).exists() or page.memberships.filter(user=request.user).exists()):
        raise PermissionDenied("You do not have access to this page.")

    counts = {
        "draft": page.posts.filter(state=Post.STATE_DRAFT).count(),
        "in_review": page.posts.filter(state=Post.STATE_IN_REVIEW).count(),
        "approved": page.posts.filter(state=Post.STATE_APPROVED).count(),
        "scheduled": page.posts.filter(state=Post.STATE_SCHEDULED).count(),
        "held": page.posts.filter(state=Post.STATE_HELD).count(),
        "published": page.posts.filter(state=Post.STATE_PRACTICE_PUBLISHED).count(),
        "rejected": page.posts.filter(state=Post.STATE_REJECTED).count(),
        "expired": page.posts.filter(state=Post.STATE_EXPIRED).count(),
    }

    active_stop = get_active_emergency_stop(page=page)
    memberships = page.memberships.select_related("user").order_by("role", "user__username")
    rules = page.routing_rules.filter(enabled=True)

    can_manage = can(request.user, "manage_scheduled_posts", page)

    return render(
        request,
        "accounts/pages/page_overview.html",
        {
            "page": page,
            "counts": counts,
            "active_stop": active_stop,
            "memberships": memberships,
            "rules": rules,
            "can_manage": can_manage,
        },
    )


@login_required
def all_posts(request, slug=None):
    """List of all posts with state filters and search."""
    page = None
    if slug:
        page = get_object_or_404(InstagramPage, slug=slug)
        if not (request.user.groups.filter(name=ROLE_ADMIN).exists() or page.memberships.filter(user=request.user).exists()):
            raise PermissionDenied("You do not have access to this page.")
        qs = page.posts.all()
    else:
        is_admin = request.user.groups.filter(name=ROLE_ADMIN).exists()
        if is_admin:
            qs = Post.objects.all()
        else:
            qs = Post.objects.filter(page__memberships__user=request.user).distinct()

    state = request.GET.get("state", "").strip()
    if state and state in dict(Post.STATE_CHOICES):
        qs = qs.filter(state=state)

    search = request.GET.get("q", "").strip()
    if search:
        qs = qs.filter(caption__icontains=search) | qs.filter(event__name__icontains=search)

    qs = qs.select_related("page", "event", "approved_by").order_by("-updated_at")

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get("p", 1))

    return render(
        request,
        "accounts/pages/all_posts.html",
        {
            "page": page,
            "page_obj": page_obj,
            "selected_state": state,
            "states": Post.STATE_CHOICES,
            "search": search,
        },
    )


@login_required
def page_calendar(request, slug=None):
    """Calendar view showing scheduled slots and posts."""
    page = None
    if slug:
        page = get_object_or_404(InstagramPage, slug=slug)
        if not (request.user.groups.filter(name=ROLE_ADMIN).exists() or page.memberships.filter(user=request.user).exists()):
            raise PermissionDenied("You do not have access to this page.")
        posts_qs = page.posts.filter(state=Post.STATE_SCHEDULED)
    else:
        is_admin = request.user.groups.filter(name=ROLE_ADMIN).exists()
        if is_admin:
            posts_qs = Post.objects.filter(state=Post.STATE_SCHEDULED)
        else:
            posts_qs = Post.objects.filter(page__memberships__user=request.user, state=Post.STATE_SCHEDULED).distinct()

    scheduled_posts = posts_qs.select_related("page", "event").order_by("scheduled_for")

    # If rescheduling POST
    if request.method == "POST":
        post_id = request.POST.get("post_id")
        new_time_str = request.POST.get("scheduled_for")
        post = get_object_or_404(Post, pk=post_id)
        if not can(request.user, "manage_scheduled_posts", post.page):
            raise PermissionDenied("Cannot manage scheduled posts on this page.")
        if new_time_str:
            import zoneinfo
            from datetime import datetime
            try:
                dt = datetime.fromisoformat(new_time_str)
                if timezone.is_naive(dt):
                    dt = timezone.make_aware(dt, zoneinfo.ZoneInfo("Asia/Kolkata"))
                schedule_post(post, actor=request.user, manual_time=dt, confirm_warning=True)
                messages.success(request, f"Post rescheduled to {dt.strftime('%d %b %Y %H:%M')}.")
            except Exception as exc:  # noqa: BLE001
                messages.error(request, f"Reschedule failed: {exc}")
        if slug:
            return redirect("accounts:page_calendar_detail", slug=slug)
        return redirect("accounts:calendar")

    return render(
        request,
        "accounts/pages/calendar.html",
        {
            "page": page,
            "scheduled_posts": scheduled_posts,
            "pages": InstagramPage.objects.all() if not page else [page],
        },
    )


@login_required
def page_schedule_limits(request, slug):
    """Edit page schedule limits and publishing rules."""
    page = get_object_or_404(InstagramPage, slug=slug)
    if not can(request.user, "manage_scheduled_posts", page):
        raise PermissionDenied("You cannot manage schedule limits on this page.")

    errors = []
    if request.method == "POST":
        daily_cap_raw = request.POST.get("daily_cap", "").strip()
        min_gap_raw = request.POST.get("min_gap_minutes", "").strip()
        lead_min_raw = request.POST.get("lead_min_days", "").strip()
        lead_max_raw = request.POST.get("lead_max_days", "").strip()
        account_type = request.POST.get("account_type", page.account_type).strip().lower()
        windows_raw = request.POST.get("windows", "").strip()
        two_approvals = request.POST.get("require_two_approvals") == "on"
        diff_editor = request.POST.get("require_different_editor") == "on"

        # Check ALLOW_LIVE_MODE
        if account_type == "live" and not getattr(settings, "ALLOW_LIVE_MODE", False):
            errors.append(
                "Refused: Switching to Live mode is blocked because ALLOW_LIVE_MODE is False (live mode is deferred to Spec 008)."
            )

        # Check two approvals approver count
        if two_approvals:
            approver_count = page.memberships.filter(
                role__in=[PageMembership.ROLE_APPROVER, PageMembership.ROLE_PAGE_MANAGER]
            ).count()
            if approver_count < 2:
                errors.append(
                    f"Two-approval requirement cannot be enabled: page has {approver_count} approver/manager (minimum 2 required)."
                )

        parsed_windows = page.windows
        if windows_raw:
            try:
                parsed_windows = json.loads(windows_raw)
            except json.JSONDecodeError:
                errors.append("Windows must be valid JSON (e.g. [['09:00', '13:00'], ['17:00', '21:00']]).")

        try:
            daily_cap = int(daily_cap_raw) if daily_cap_raw else page.daily_cap
            min_gap = int(min_gap_raw) if min_gap_raw else page.min_gap_minutes
            lead_min = int(lead_min_raw) if lead_min_raw else page.lead_min_days
            lead_max = int(lead_max_raw) if lead_max_raw else page.lead_max_days
        except ValueError:
            errors.append("Limits (daily cap, min gap, lead days) must be integers.")

        if not errors:
            old_snapshot = {
                "daily_cap": page.daily_cap,
                "min_gap_minutes": page.min_gap_minutes,
                "lead_min_days": page.lead_min_days,
                "lead_max_days": page.lead_max_days,
                "require_two_approvals": page.require_two_approvals,
                "require_different_editor": page.require_different_editor,
                "account_type": page.account_type,
                "windows": page.windows,
            }

            page.daily_cap = daily_cap
            page.min_gap_minutes = min_gap
            page.lead_min_days = lead_min
            page.lead_max_days = lead_max
            page.account_type = account_type
            page.windows = parsed_windows
            page.require_two_approvals = two_approvals
            page.require_different_editor = diff_editor
            page.save()

            # Record SettingsVersion
            SettingsVersion.objects.create(
                model="InstagramPage",
                object_id=str(page.pk),
                snapshot={
                    "old": old_snapshot,
                    "new": {
                        "daily_cap": page.daily_cap,
                        "min_gap_minutes": page.min_gap_minutes,
                        "lead_min_days": page.lead_min_days,
                        "lead_max_days": page.lead_max_days,
                        "require_two_approvals": page.require_two_approvals,
                        "require_different_editor": page.require_different_editor,
                        "account_type": page.account_type,
                        "windows": page.windows,
                    },
                },
                changed_by=request.user,
                note="Updated schedule and limits via UI.",
            )

            audit(
                action="page.settings_updated",
                actor=request.user,
                target=page,
                page=page,
                metadata={"daily_cap": daily_cap, "min_gap_minutes": min_gap},
            )

            # Re-plan scheduled posts
            replan_page(page, actor=request.user)

            messages.success(request, f"Updated schedule limits for {page.name}. Scheduled slots re-planned.")
            return redirect("accounts:page_overview", slug=page.slug)

    return render(
        request,
        "accounts/pages/schedule_limits.html",
        {
            "page": page,
            "errors": errors,
            "windows_json": json.dumps(page.windows),
        },
    )


@login_required
def page_team(request, slug):
    """View and manage team memberships for a page."""
    page = get_object_or_404(InstagramPage, slug=slug)
    can_manage_team = (
        request.user.groups.filter(name=ROLE_ADMIN).exists()
        or page.memberships.filter(user=request.user, role=PageMembership.ROLE_PAGE_MANAGER).exists()
    )

    if request.method == "POST" and can_manage_team:
        action = request.POST.get("action")
        if action == "add_member":
            username = request.POST.get("username", "").strip()
            role = request.POST.get("role", "").strip()
            user_to_add = User.objects.filter(username=username, is_active=True).first()
            if not user_to_add:
                messages.error(request, f"User '{username}' not found or inactive.")
            elif role not in [
                PageMembership.ROLE_PAGE_MANAGER,
                PageMembership.ROLE_APPROVER,
                PageMembership.ROLE_EDITOR,
                PageMembership.ROLE_VIEWER,
            ]:
                messages.error(request, f"Invalid role '{role}'.")
            else:
                _membership, created = PageMembership.objects.update_or_create(
                    user=user_to_add,
                    page=page,
                    defaults={"role": role},
                )
                audit(
                    action="page.member_added" if created else "page.member_updated",
                    actor=request.user,
                    target=page,
                    page=page,
                    metadata={"user": user_to_add.username, "role": role},
                )
                messages.success(request, f"User '{username}' is now {role} on {page.name}.")
                return redirect("accounts:page_team", slug=page.slug)

        elif action == "remove_member":
            membership_id = request.POST.get("membership_id")
            mem = page.memberships.filter(pk=membership_id).first()
            if mem:
                target_user = mem.user
                mem.delete()
                audit(
                    action="page.member_removed",
                    actor=request.user,
                    target=page,
                    page=page,
                    metadata={"user": target_user.username},
                )
                messages.success(request, f"Removed '{target_user.username}' from {page.name}.")
                return redirect("accounts:page_team", slug=page.slug)

    memberships = page.memberships.select_related("user").order_by("role", "user__username")
    available_roles = [
        (PageMembership.ROLE_PAGE_MANAGER, "Page Manager"),
        (PageMembership.ROLE_APPROVER, "Approver"),
        (PageMembership.ROLE_EDITOR, "Editor"),
        (PageMembership.ROLE_VIEWER, "Viewer"),
    ]

    return render(
        request,
        "accounts/pages/team.html",
        {
            "page": page,
            "memberships": memberships,
            "can_manage_team": can_manage_team,
            "available_roles": available_roles,
        },
    )


@login_required
def toggle_emergency_stop_view(request, slug=None):
    """Activate or clear emergency stop (global or page-scoped)."""
    if request.method != "POST":
        return redirect("accounts:home")

    action = request.POST.get("action")  # 'activate' or 'clear'
    reason = request.POST.get("reason", "").strip()

    page = None
    if slug:
        page = get_object_or_404(InstagramPage, slug=slug)

    try:
        if action == "activate":
            scope = EmergencyStop.SCOPE_PAGE if page else EmergencyStop.SCOPE_GLOBAL
            activate_emergency_stop(scope, page=page, actor=request.user, reason=reason)
            messages.warning(
                request,
                f"Emergency stop ({scope}) ACTIVATED for {page.name if page else 'all pages'}.",
            )
        elif action == "clear":
            stop_id = request.POST.get("stop_id")
            if stop_id:
                stop = get_object_or_404(EmergencyStop, pk=stop_id)
            else:
                stop = get_active_emergency_stop(page=page)
            if stop:
                clear_emergency_stop(stop, actor=request.user)
                messages.success(
                    request,
                    f"Emergency stop ({stop.scope}) CLEARED for {page.name if page else 'all pages'}.",
                )
    except PermissionDenied as e:
        messages.error(request, str(e))
    except Exception as e:  # noqa: BLE001
        messages.error(request, f"Emergency stop operation failed: {e}")

    if page:
        return redirect("accounts:page_overview", slug=page.slug)
    return redirect("accounts:pages_list")
