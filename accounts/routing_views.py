"""Spec 005 admin pages: categories, review, routing rules, templates, blocklists."""
from __future__ import annotations

from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.models import InstagramPage
from accounts.permissions import can
from accounts.services import audit
from accounts_access import protected_view
from lumacrawl.models import (
    BlocklistKeyword, Category, Event, Host, PageCategory, RoutingDecision,
    RoutingConfig, RoutingRule, SettingsVersion, Template,
)
from lumacrawl.routing_service import create_draft, rule_matches


def _has(action):
    return lambda user, request, *args, **kwargs: can(user, action)


def _actor_pages(user):
    if user.groups.filter(name="Admin").exists():
        return InstagramPage.objects.all()
    return InstagramPage.objects.filter(memberships__user=user).distinct()


def _snapshot(obj, fields, user, note=""):
    SettingsVersion.objects.create(
        model=obj.__class__.__name__,
        object_id=str(obj.pk),
        snapshot={field: getattr(obj, field) for field in fields},
        changed_by=user,
        note=note,
    )


def _revert(obj, version, fields, user):
    snapshot = version.snapshot or {}
    _snapshot(obj, fields, user, note=f"before revert to {version.pk}")
    for field in fields:
        if field in snapshot:
            setattr(obj, field, snapshot[field])
    obj.save()


@protected_view(permission=_has("manage_categories"))
def categories(request):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save":
            slug = request.POST.get("slug", "").strip().lower()
            if not slug:
                messages.error(request, "A slug is required.")
                return redirect("accounts:routing_categories")
            category = Category.objects.filter(slug=slug).first()
            created = category is None
            if created:
                category = Category(slug=slug)
            old = {field: getattr(category, field) for field in ("name", "keywords", "hashtags", "weight", "is_launch")}
            category.name = request.POST.get("name", "").strip() or slug
            category.keywords = _split(request.POST.get("keywords"))
            category.hashtags = _split(request.POST.get("hashtags"))
            try:
                category.weight = float(request.POST.get("weight") or 1.0)
            except ValueError:
                category.weight = 1.0
            category.is_launch = request.POST.get("is_launch") == "on"
            category.save()
            if not created:
                SettingsVersion.objects.create(
                    model="Category", object_id=str(category.pk), snapshot=old,
                    changed_by=request.user, note="before save",
                )
            audit(
                "category.saved", actor=request.user, target=category,
                metadata={"slug": category.slug, "is_launch": category.is_launch},
            )
            messages.success(request, f"Saved category {category.name}.")
        elif action == "link_page":
            category = get_object_or_404(Category, pk=request.POST.get("category"))
            page = get_object_or_404(InstagramPage, pk=request.POST.get("page"))
            PageCategory.objects.get_or_create(page=page, category=category)
            audit(
                "category.page_linked", actor=request.user, page=page,
                metadata={"category": category.slug},
            )
            messages.success(request, f"Linked {category.name} to {page.name}.")
        elif action == "unlink_page":
            link = get_object_or_404(PageCategory, pk=request.POST.get("link"))
            audit(
                "category.page_unlinked", actor=request.user, page=link.page,
                metadata={"category": link.category.slug},
            )
            link.delete()
            messages.success(request, "Removed the page mapping.")
        return redirect("accounts:routing_categories")

    rows = []
    for category in Category.objects.prefetch_related("page_categories__page"):
        rows.append({
            "category": category,
            "keywords": ", ".join(category.keywords or []),
            "hashtags": " ".join(category.hashtags or []),
            "pages": [link.page for link in category.page_categories.all()],
            "links": list(category.page_categories.all()),
        })
    return render(request, "accounts/routing/categories.html", {
        "rows": rows,
        "pages": InstagramPage.objects.order_by("name"),
    })


def _split(value):
    return [item.strip() for item in (value or "").replace("\n", ",").split(",") if item.strip()]


@protected_view(permission=_has("review_events"))
def needs_review(request):
    if request.method == "POST":
        action = request.POST.get("action")
        event = get_object_or_404(Event, pk=request.POST.get("event"))
        if action == "dismiss":
            event.review_dismissed = True
            event.save(update_fields=["review_dismissed"])
            audit("event.review_dismissed", actor=request.user, target=event)
            messages.success(request, "Dismissed from review.")
        elif action == "assign_category":
            category = get_object_or_404(Category, pk=request.POST.get("category"))
            values = [item for item in (event.categories or []) if item]
            if category.slug not in values:
                values.append(category.slug)
            event.categories = values
            event.review_dismissed = True
            event.save(update_fields=["categories", "review_dismissed"])
            audit(
                "event.category_assigned", actor=request.user, target=event,
                metadata={"category": category.slug},
            )
            messages.success(request, f"Assigned {category.name}.")
        elif action == "assign_page":
            page = get_object_or_404(InstagramPage, pk=request.POST.get("page"))
            category = page.page_categories.select_related("category").first()
            RoutingDecision.objects.create(
                event=event, page=page, outcome=RoutingDecision.OUTCOME_ROUTED,
                score=100, reason="Manually assigned on Needs review.", run_id="manual",
            )
            post = create_draft(event, page, category.category if category else None)
            event.review_dismissed = True
            event.save(update_fields=["review_dismissed"])
            audit("event.page_assigned", actor=request.user, target=event, page=page)
            if post is None:
                messages.warning(request, "Assignment saved, but a draft could not be created.")
            else:
                messages.success(request, f"Draft created for {page.name}.")
        return redirect("accounts:needs_review")

    now = timezone.now()
    identifiers = list(
        RoutingDecision.objects.filter(outcome=RoutingDecision.OUTCOME_REVIEW)
        .order_by("-created_at").values_list("event_id", flat=True)[:500]
    )
    reviewed = list(
        Event.objects.filter(pk__in=set(identifiers), review_dismissed=False, start_at__gt=now, is_out_of_scope=False)
        .prefetch_related("event_hosts__host")
    )
    uncategorised = list(
        Event.objects.filter(
            start_at__gt=now, is_partial=False, review_dismissed=False, is_out_of_scope=False,
        ).filter(Q(categories=[]) | Q(categories__isnull=True))
        .exclude(pk__in=[event.pk for event in reviewed])[:50]
    )
    events = reviewed + uncategorised
    latest = {}
    for decision in RoutingDecision.objects.filter(event__in=events).order_by("-created_at"):
        latest.setdefault(decision.event_id, decision)
    rows = [{"event": event, "decision": latest.get(event.pk)} for event in events]
    return render(request, "accounts/routing/review.html", {
        "rows": rows,
        "categories": Category.objects.order_by("name"),
        "pages": _actor_pages(request.user).order_by("name"),
    })


@protected_view(permission=_has("manage_routing_rules"))
def routing_rules(request):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save":
            rule_id = request.POST.get("rule_id")
            rule = get_object_or_404(RoutingRule, pk=rule_id) if rule_id else RoutingRule()
            page = get_object_or_404(InstagramPage, pk=request.POST.get("page"))
            if rule_id:
                _snapshot(rule, ["name", "conditions", "enabled", "page_id"], request.user, "before save")
            rule.page = page
            rule.name = request.POST.get("name", "").strip() or "Untitled rule"
            rule.conditions = {
                "category_any": _split(request.POST.get("category_any")),
                "text_any": _split(request.POST.get("text_any")),
                "city_in": _split(request.POST.get("city_in")),
                "text_not": _split(request.POST.get("text_not")),
            }
            rule.enabled = request.POST.get("enabled", "on") == "on"
            rule.save()
            if not rule_id:
                _snapshot(rule, ["name", "conditions", "enabled", "page_id"], request.user, "created")
            audit("routing_rule.saved", actor=request.user, target=rule, page=page,
                  metadata={"rule": rule.name})
            messages.success(request, f"Saved rule {rule.name}.")
        elif action == "test":
            page = get_object_or_404(InstagramPage, pk=request.POST.get("page"))
            candidate = RoutingRule(
                page=page, name="test",
                conditions={
                    "category_any": _split(request.POST.get("category_any")),
                    "text_any": _split(request.POST.get("text_any")),
                    "city_in": _split(request.POST.get("city_in")),
                    "text_not": _split(request.POST.get("text_not")),
                },
            )
            matches = [
                event for event in Event.objects.filter(start_at__gt=timezone.now(), is_partial=False, is_out_of_scope=False)
                if rule_matches(candidate, event)
            ]
            return render(request, "accounts/routing/rules.html", {
                "rows": _rule_rows(),
                "pages": _actor_pages(request.user).order_by("name"),
                "test_result": {"count": len(matches), "samples": matches[:20]},
                "form": request.POST,
            })
        elif action == "revert":
            rule = get_object_or_404(RoutingRule, pk=request.POST.get("rule_id"))
            version = get_object_or_404(SettingsVersion, pk=request.POST.get("version"))
            _revert(rule, version, ["name", "conditions", "enabled", "page_id"], request.user)
            audit("routing_rule.reverted", actor=request.user, target=rule,
                  metadata={"version": version.pk})
            messages.success(request, "Rule reverted.")
        elif action == "toggle":
            rule = get_object_or_404(RoutingRule, pk=request.POST.get("rule_id"))
            rule.enabled = not rule.enabled
            rule.save(update_fields=["enabled", "updated_at"])
            audit("routing_rule.toggled", actor=request.user, target=rule,
                  metadata={"enabled": rule.enabled})
        return redirect("accounts:routing_rules")

    versions = {}
    for version in SettingsVersion.objects.filter(model="RoutingRule")[:200]:
        versions.setdefault(version.object_id, []).append(version)
    return render(request, "accounts/routing/rules.html", {
        "rows": _rule_rows(versions),
        "pages": _actor_pages(request.user).order_by("name"),
    })


def _rule_rows(versions=None):
    versions = versions or {}
    return [
        {"rule": rule, "versions": versions.get(str(rule.pk), [])}
        for rule in RoutingRule.objects.select_related("page")
    ]


def _sample_event(page):
    slugs = list(page.page_categories.values_list("category__slug", flat=True))
    events = Event.objects.filter(start_at__gt=timezone.now(), is_partial=False, is_out_of_scope=False).order_by("start_at")
    for event in events[:200]:
        values = {
            str(item.get("slug") if isinstance(item, dict) else item).lower()
            for item in (event.categories or [])
        }
        if slugs and values.intersection(slugs):
            return event
    return events.first()


@protected_view(permission=_has("manage_templates"))
def templates(request):
    if request.method == "POST":
        action = request.POST.get("action")
        page = get_object_or_404(InstagramPage, pk=request.POST.get("page"))
        kind = request.POST.get("kind")
        if action == "save" and kind in (Template.KIND_IMAGE, Template.KIND_CAPTION):
            definition = {}
            if kind == Template.KIND_IMAGE:
                definition = {
                    "html": request.POST.get("html", ""),
                    "css": request.POST.get("css", ""),
                    "eyebrow": request.POST.get("eyebrow", ""),
                    "accent": request.POST.get("accent", "#38bdf8"),
                    "background": request.POST.get("background", "#0b1220"),
                }
            else:
                definition = {
                    "body": request.POST.get("body", ""),
                    "alt": request.POST.get("alt", ""),
                    "hashtags": _split(request.POST.get("hashtags")),
                }
            previous = page.templates.filter(kind=kind, is_active=True).order_by("-version").first()
            version = (previous.version + 1) if previous else 1
            if previous:
                previous.is_active = False
                previous.save(update_fields=["is_active", "updated_at"])
            template = Template.objects.create(
                page=page, kind=kind, definition=definition, is_active=True, version=version,
            )
            audit("template.saved", actor=request.user, target=template, page=page,
                  metadata={"kind": kind, "version": version})
            messages.success(request, f"Saved {kind} template version {version}.")
        elif action == "revert":
            template = get_object_or_404(Template, pk=request.POST.get("template"))
            definition = template.definition
            current = page.templates.filter(kind=template.kind, is_active=True).order_by("-version").first()
            version = (current.version + 1) if current else 1
            page.templates.filter(kind=template.kind, is_active=True).update(is_active=False)
            copy = Template.objects.create(
                page=page, kind=template.kind, definition=definition,
                is_active=True, version=version,
            )
            audit("template.reverted", actor=request.user, target=copy, page=page,
                  metadata={"from": template.pk, "version": version})
            messages.success(request, f"Reverted {template.kind} template.")
        return redirect("accounts:routing_templates")

    page_rows = []
    for page in _actor_pages(request.user).order_by("name"):
        active_caption = page.templates.filter(kind=Template.KIND_CAPTION, is_active=True).order_by("-version").first()
        sample = _sample_event(page)
        sample_caption = ""
        if sample and active_caption:
            from lumacrawl import rendering
            category = page.page_categories.select_related("category").first()
            sample_caption = rendering.render_caption(
                sample, page, active_caption, category.category if category else None
            )
        page_rows.append({
            "page": page,
            "image": page.templates.filter(kind=Template.KIND_IMAGE).order_by("-version"),
            "caption": page.templates.filter(kind=Template.KIND_CAPTION).order_by("-version"),
            "active_image": page.templates.filter(kind=Template.KIND_IMAGE, is_active=True).order_by("-version").first(),
            "active_caption": active_caption,
            "sample": sample,
            "sample_caption": sample_caption,
        })
    return render(request, "accounts/routing/templates.html", {
        "page_rows": page_rows,
        "pages": _actor_pages(request.user).order_by("name"),
    })


@protected_view(permission=_has("manage_blocklists"))
def blocklists(request):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "add_keyword":
            keyword = request.POST.get("keyword", "").strip()
            if keyword:
                BlocklistKeyword.objects.get_or_create(
                    keyword=keyword, defaults={"reason": request.POST.get("reason", "")}
                )
                audit("blocklist.keyword_added", actor=request.user,
                      metadata={"keyword": keyword})
                messages.success(request, "Keyword added.")
        elif action == "remove_keyword":
            keyword = get_object_or_404(BlocklistKeyword, pk=request.POST.get("keyword_id"))
            audit("blocklist.keyword_removed", actor=request.user,
                  metadata={"keyword": keyword.keyword})
            keyword.delete()
            messages.success(request, "Keyword removed.")
        elif action in {"restore_host", "opt_out_host"}:
            host = get_object_or_404(Host, pk=request.POST.get("host_id"))
            if action == "opt_out_host":
                host.clear_profile(reason=request.POST.get("reason", "Owner request"))
                audit("host.opted_out", actor=request.user, target=host)
                messages.success(request, "Host opted out and profile cleared.")
            else:
                host.opted_out = False
                host.opted_out_at = None
                host.excluded = False
                host.save(update_fields=["opted_out", "opted_out_at", "excluded"])
                audit("host.opt_out_restored", actor=request.user, target=host)
                messages.success(request, "Host opt-out lifted; cleared fields stay empty.")
        return redirect("accounts:blocklists")

    return render(request, "accounts/routing/blocklists.html", {
        "keywords": BlocklistKeyword.objects.order_by("keyword"),
        "hosts": Host.objects.filter(opted_out=True).order_by("name")[:100],
        "config": RoutingConfig.load(),
    })
