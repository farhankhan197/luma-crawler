"""Views for scraper run history and operator controls."""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from accounts.permissions import can
from accounts_access import protected_view
from lumacrawl.models import CrawlControl, CrawlRun, RunProfile
from lumacrawl.run_control import send_run_report
from lumacrawl.run_control import pause_run, resume_run, start_run, stop_run


def _requires_run_access(user, request, *args, **kwargs):
    return can(user, "run_scraper")


@protected_view(permission=_requires_run_access)
@require_http_methods(["GET", "POST"])
def runs(request):
    if request.method == "POST":
        profile_slug = request.POST.get("profile", "")
        try:
            run = start_run(actor=request.user, profile_slug=profile_slug)
        except (ValidationError, RunProfile.DoesNotExist) as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Crawl started in a separate process.")
            return redirect("accounts:run_detail", run_id=run.pk)

    active_run = CrawlRun.objects.filter(active_slot=1).first()
    from django.conf import settings
    active_scope = getattr(settings, "CRAWLER_SCOPE", "IN")
    context = {
        "runs": CrawlRun.objects.select_related("profile", "started_by").order_by("-started_at")[:50],
        "profiles": RunProfile.objects.filter(enabled=True),
        "active_run": active_run,
        "control": CrawlControl.objects.filter(pk=1).first(),
        "active_scope": active_scope,
        "active_scope_label": "India events" if active_scope == "IN" else "All events",
    }
    return render(request, "accounts/scraper/runs.html", context)


@protected_view(permission=_requires_run_access)
@require_http_methods(["GET", "POST"])
def run_detail(request, run_id):
    run = get_object_or_404(CrawlRun.objects.select_related("profile", "started_by"), pk=run_id)
    if request.method == "POST":
        action = request.POST.get("action", "")
        try:
            if action == "pause":
                pause_run(run_id=run.pk, actor=request.user)
                messages.success(request, "Run paused. In-flight requests will finish first.")
            elif action == "resume":
                resume_run(run_id=run.pk, actor=request.user)
                messages.success(request, "Run resumed.")
            elif action == "stop":
                stop_run(run_id=run.pk, actor=request.user)
                messages.success(request, "Stop requested. In-flight requests will finish first.")
            else:
                raise ValidationError("Choose a valid run action.")
        except (ValidationError, CrawlRun.DoesNotExist) as exc:
            messages.error(request, str(exc))
        return redirect("accounts:run_detail", run_id=run.pk)

    run.refresh_from_db()
    if run.finished_at and not run.report_sent_at:
        send_run_report(run)
        run.refresh_from_db()
    return render(
        request,
        "accounts/scraper/run_detail.html",
        {"run": run, "control": CrawlControl.objects.filter(pk=1).first()},
    )
