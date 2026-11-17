"""Spec 004 Data quality page: count known problems and run fix commands."""
from __future__ import annotations

from django.contrib import messages
from django.core.management import call_command
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import can
from accounts.services import audit
from accounts_access import protected_view
from lumacrawl.management.commands.clean_targets import _target_groups
from lumacrawl.models import CrawlTarget, Event, Host

# Each fix button runs an existing management command. Network commands keep
# the polite limits from Spec 001. The page itself never fetches anything.
FIX_COMMANDS = {
    "descriptions": ("retry_blank_descriptions", {"limit": 7, "apply": True}),
    "targets": ("clean_targets", {"apply": True}),
    "sweeps": ("enqueue_host_sweeps", {"apply": True}),
    "coordinates": ("geocode_india_events", {}),
}


def _duplicate_target_counts():
    groups, malformed = _target_groups(CrawlTarget.objects.order_by("pk"))
    duplicate_groups = [rows for rows in groups.values() if len(rows) > 1]
    return {
        "duplicate_groups": len(duplicate_groups),
        "duplicate_rows": sum(len(rows) - 1 for rows in duplicate_groups),
        "malformed": len(malformed),
        "examples": [
            {"url": target.url, "canonical": canonical, "pk": target.pk}
            for target, canonical in malformed[:10]
        ],
    }


def quality_problems():
    """Return the four problem counts shown on the page."""
    return {
        "descriptions": Event.objects.filter(
            is_partial=False, description="",
        ).count(),
        "targets": _duplicate_target_counts(),
        "sweeps": Host.objects.filter(
            past_events_complete=False, excluded=False, opted_out=False,
        ).count(),
        "coordinates": Event.objects.filter(
            is_partial=False, lat__isnull=True, lng__isnull=True,
        ).count(),
    }


def _has(action):
    return lambda user, request, *args, **kwargs: can(user, action)


@protected_view(permission=_has("run_scraper"))
def quality(request):
    problems = quality_problems()
    return render(request, "accounts/data/quality.html", {
        "problems": problems,
        "can_fix": can(request.user, "run_scraper"),
    })


@protected_view(permission=_has("run_scraper"))
@require_POST
def run_fix(request, action):
    command = FIX_COMMANDS.get(action)
    if command is None:
        messages.error(request, "Unknown data quality action.")
        return redirect("accounts:quality")

    name, options = command
    try:
        call_command(name, **options)
    except Exception as exc:  # command failures must not break the page
        messages.error(request, f"{name} failed: {exc}")
    else:
        messages.success(request, f"Ran {name}.")
    audit(
        "quality.fix_run",
        actor=request.user,
        metadata={"command": name, "options": sorted(options), "page": "/scraper/quality/"},
    )
    return redirect("accounts:quality")
