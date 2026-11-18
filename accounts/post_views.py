"""Spec 006 views: Review queue, Post page, Diff, Comments, Scheduler & Limits."""
from __future__ import annotations

from datetime import datetime, timedelta

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from accounts.models import AuditLog, InstagramPage
from accounts.permissions import can
from accounts.services import audit
from accounts_access import protected_view
from lumacrawl.approval_service import (
    REJECTION_REASONS,
    add_comment,
    approve,
    edit_post,
    reject,
    reopen,
)
from lumacrawl.models import Post, Template
from lumacrawl.post_scheduler import (
    SchedulingError,
    SchedulingWarning,
    get_page_timezone,
    schedule_post,
)
from lumacrawl.rejection_suggestions import (
    apply_exclusion_rule,
    detect_rejection_suggestions,
)


def _has(action):
    return lambda user, request, *args, **kwargs: can(user, action)


def _actor_pages(user, action="browse_events_hosts"):
    if user.groups.filter(name="Admin").exists():
        return InstagramPage.objects.all()
    # Check permissions
    pages = InstagramPage.objects.filter(memberships__user=user).distinct()
    return [p for p in pages if can(user, action, p)]


@protected_view(permission=_has("approve_posts"))
def review_queue(request):
    """Review queue with one-by-one mode, filters, bulk approve, undo, and rejection suggestions."""
    user = request.user
    accessible_pages = _actor_pages(user, "approve_posts")

    page_id = request.GET.get("page")
    city = request.GET.get("city", "").strip()
    category = request.GET.get("category", "").strip()
    mode = request.GET.get("mode", "list")  # 'list' or 'one-by-one'
    current_index = int(request.GET.get("idx", 0))

    qs = Post.objects.filter(
        page__in=accessible_pages,
        state=Post.STATE_IN_REVIEW,
    ).select_related("page", "event").order_by("created_at")

    if page_id:
        qs = qs.filter(page_id=page_id)
    if city:
        qs = qs.filter(event__city__icontains=city)
    if category:
        qs = qs.filter(
            Q(event__category_tag__icontains=category)
            | Q(page__page_categories__category__name__icontains=category)
        ).distinct()

    total_count = qs.count()

    # Rejection suggestions for current filtered page (or first accessible page)
    suggestions = []
    target_page = None
    if page_id:
        target_page = InstagramPage.objects.filter(pk=page_id).first()
    elif accessible_pages:
        target_page = accessible_pages[0] if isinstance(accessible_pages, list) else accessible_pages.first()

    if target_page and can(user, "manage_routing_rules", target_page):
        suggestions = detect_rejection_suggestions(target_page)

    # 10-minute undo availability check
    ten_mins_ago = timezone.now() - timedelta(minutes=10)
    recent_bulk_log = AuditLog.objects.filter(
        actor=user,
        action="post.bulk_approved",
        created_at__gte=ten_mins_ago,
    ).order_by("-created_at").first()

    current_post = None
    if mode == "one-by-one" and total_count > 0:
        if current_index >= total_count:
            current_index = total_count - 1
        current_post = qs[current_index]

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("p", 1))

    return render(
        request,
        "accounts/review_queue.html",
        {
            "posts": page_obj,
            "total_count": total_count,
            "pages": accessible_pages,
            "selected_page": page_id,
            "city": city,
            "category": category,
            "mode": mode,
            "current_index": current_index,
            "current_post": current_post,
            "suggestions": suggestions,
            "target_page": target_page,
            "rejection_reasons": REJECTION_REASONS,
            "can_undo": recent_bulk_log is not None,
            "undo_log_id": recent_bulk_log.pk if recent_bulk_log else None,
        },
    )


@protected_view(permission=_has("approve_posts"))
def post_action(request, post_id):
    """Handles individual post approve, reject, or reopen from review queue or post page."""
    post = get_object_or_404(Post, pk=post_id)
    if not can(request.user, "approve_posts", post.page):
        raise PermissionDenied("You do not have permission to approve or reject posts on this page.")

    action = request.POST.get("action")
    next_url = request.POST.get("next") or reverse("accounts:review_queue")

    try:
        if action == "approve":
            approve(post, actor=request.user)
            messages.success(request, f"Post #{post.pk} approved.")
            # Automatically attempt scheduler placement
            try:
                schedule_post(post, actor=request.user)
                messages.info(request, f"Post #{post.pk} automatically scheduled for {post.scheduled_for}.")
            except (SchedulingError, SchedulingWarning):
                pass  # Remains in approved state for manual or queue scheduling

        elif action == "reject":
            reason_code = request.POST.get("reason_code")
            reason_text = request.POST.get("reason_text", "")
            reject(post, actor=request.user, reason_code=reason_code, reason_text=reason_text)
            messages.warning(request, f"Post #{post.pk} rejected.")

        elif action == "reopen":
            reopen(post, actor=request.user)
            messages.info(request, f"Post #{post.pk} reopened to draft.")

    except Exception as e:  # noqa: BLE001
        messages.error(request, str(e))

    return redirect(next_url)


@protected_view(permission=_has("approve_posts"))
def bulk_approve(request):
    """Bulk approve selected posts with preview and 10-minute undo recording."""
    if request.method == "POST":
        post_ids = request.POST.getlist("selected_posts")
        if not post_ids:
            messages.error(request, "No posts selected for approval.")
            return redirect("accounts:review_queue")

        posts = Post.objects.filter(pk__in=post_ids, state=Post.STATE_IN_REVIEW)
        approved_ids = []
        for p in posts:
            if can(request.user, "approve_posts", p.page):
                try:
                    approve(p, actor=request.user)
                    approved_ids.append(p.pk)
                    try:
                        schedule_post(p, actor=request.user)
                    except Exception:  # noqa: BLE001, S110
                        pass
                except Exception as e:  # noqa: BLE001
                    messages.warning(request, f"Post #{p.pk} skipped: {e}")

        if approved_ids:
            audit(
                action="post.bulk_approved",
                actor=request.user,
                target=None,
                metadata={"post_ids": approved_ids, "timestamp": timezone.now().isoformat()},
            )
            messages.success(request, f"Approved {len(approved_ids)} posts.")
        else:
            messages.info(request, "No posts could be approved.")

    return redirect("accounts:review_queue")


@protected_view(permission=_has("approve_posts"))
def undo_bulk(request, log_id):
    """Undo bulk approvals within 10 minutes of execution."""
    ten_mins_ago = timezone.now() - timedelta(minutes=10)
    log = get_object_or_404(
        AuditLog, pk=log_id, actor=request.user, action="post.bulk_approved", created_at__gte=ten_mins_ago
    )

    post_ids = log.metadata.get("post_ids", [])
    reverted_count = 0
    for pid in post_ids:
        try:
            post = Post.objects.get(pk=pid)
            if post.state in (Post.STATE_APPROVED, Post.STATE_SCHEDULED):
                post.approvals.filter(approver=request.user).delete()
                post.scheduled_for = None
                post.state = Post.STATE_IN_REVIEW
                post.save()
                reverted_count += 1
        except Post.DoesNotExist:
            pass

    audit(
        action="post.bulk_approved_undone",
        actor=request.user,
        target=None,
        metadata={"original_log_id": log.pk, "reverted_count": reverted_count},
    )
    messages.info(request, f"Undid bulk action: reverted {reverted_count} posts back to In Review.")
    return redirect("accounts:review_queue")


@protected_view(permission=_has("browse_events_hosts"))
def post_detail(request, post_id):
    """Post page with phone preview, editors, drafted vs current diff, history, and comments."""
    post = get_object_or_404(
        Post.objects.select_related("page", "event", "approved_by"),
        pk=post_id,
    )
    user = request.user

    can_edit = can(user, "edit_drafts", post.page)
    can_approve = can(user, "approve_posts", post.page)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "edit" and can_edit:
            caption = request.POST.get("caption")
            alt_text = request.POST.get("alt_text")
            image_url = request.POST.get("image_url")
            scheduled_str = request.POST.get("scheduled_for")
            scheduled_dt = None
            if scheduled_str:
                tz = get_page_timezone(post.page)
                try:
                    scheduled_dt = datetime.fromisoformat(scheduled_str)
                    if timezone.is_naive(scheduled_dt):
                        scheduled_dt = timezone.make_aware(scheduled_dt, tz)
                except ValueError:
                    messages.error(request, "Invalid scheduled time format.")

            edit_post(
                post,
                actor=user,
                caption=caption,
                alt_text=alt_text,
                image_url=image_url,
                scheduled_for=scheduled_dt,
            )
            messages.success(request, "Post updated.")
            return redirect("accounts:post_detail", post_id=post.pk)

        elif action == "comment":
            body = request.POST.get("body", "").strip()
            if body:
                add_comment(post, author=user, body=body)
                messages.success(request, "Comment added.")
            return redirect("accounts:post_detail", post_id=post.pk)

        elif action == "schedule_manual" and can_approve:
            scheduled_str = request.POST.get("manual_time")
            confirm_override = request.POST.get("confirm_override") == "true"
            if scheduled_str:
                tz = get_page_timezone(post.page)
                try:
                    manual_dt = datetime.fromisoformat(scheduled_str)
                    if timezone.is_naive(manual_dt):
                        manual_dt = timezone.make_aware(manual_dt, tz)
                    schedule_post(post, actor=user, manual_time=manual_dt, confirm_warning=confirm_override)
                    messages.success(request, f"Post scheduled for {post.scheduled_for}.")
                except SchedulingWarning as w:
                    # Provide confirmation prompt
                    messages.warning(request, f"Warning: {w}. Please confirm to override.")
                    return render(
                        request,
                        "accounts/post_detail.html",
                        _build_post_context(post, user, can_edit, can_approve, pending_override=scheduled_str, override_warning=str(w)),
                    )
                except SchedulingError as e:
                    messages.error(request, f"Cannot schedule: {e}")
            return redirect("accounts:post_detail", post_id=post.pk)

    return render(
        request,
        "accounts/post_detail.html",
        _build_post_context(post, user, can_edit, can_approve),
    )


def _build_post_context(post, user, can_edit, can_approve, pending_override=None, override_warning=None):
    # Event diff: drafted snapshot vs current live event
    diffs = []
    if post.event and post.event_snapshot:
        snap = post.event_snapshot
        event = post.event
        fields_to_check = [
            ("name", snap.get("name"), event.name),
            ("start_at", snap.get("start_at"), event.start_at.isoformat() if event.start_at else None),
            ("venue_name", snap.get("venue_name"), event.venue_name),
            ("address", snap.get("address"), event.address),
            ("is_free", snap.get("is_free"), event.is_free),
            ("price_min", snap.get("price_min"), str(event.price_min) if event.price_min is not None else None),
        ]
        for field, old_val, new_val in fields_to_check:
            if str(old_val or "") != str(new_val or ""):
                diffs.append({
                    "field": field.replace("_", " ").capitalize(),
                    "drafted": old_val or "(empty)",
                    "current": new_val or "(empty)",
                })

    # State history from AuditLog
    history = AuditLog.objects.filter(
        target_type=post._meta.label,
        target_id=str(post.pk),
    ).select_related("actor").order_by("-created_at")

    comments = post.comments.select_related("author").order_by("created_at")
    approvals = post.approvals.select_related("approver").order_by("approved_at")
    templates = Template.objects.filter(page=post.page, is_active=True)

    return {
        "post": post,
        "event": post.event,
        "diffs": diffs,
        "history": history,
        "comments": comments,
        "approvals": approvals,
        "templates": templates,
        "can_edit": can_edit,
        "can_approve": can_approve,
        "rejection_reasons": REJECTION_REASONS,
        "pending_override": pending_override,
        "override_warning": override_warning,
    }


@protected_view(permission=_has("manage_routing_rules"))
def apply_rejection_suggestion(request):
    """One-click apply of a page-scoped exclusion rule suggested by rejection patterns."""
    if request.method == "POST":
        page_id = request.POST.get("page_id")
        keyword = request.POST.get("keyword")
        page = get_object_or_404(InstagramPage, pk=page_id)
        if not can(request.user, "manage_routing_rules", page):
            raise PermissionDenied("You do not have permission to manage routing rules on this page.")

        try:
            rule = apply_exclusion_rule(page, keyword, actor=request.user)
            messages.success(request, f"Applied exclusion rule '{rule.name}' for {page.name}.")
        except Exception as e:  # noqa: BLE001
            messages.error(request, str(e))

    return redirect("accounts:review_queue")
