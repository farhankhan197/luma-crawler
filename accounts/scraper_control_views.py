"""Views for schedules, crawl scope, manual submissions, and queue review."""

from datetime import time

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from accounts.permissions import can
from accounts.services import audit
from accounts_access import protected_view
from lumacrawl.models import CrawlRun, CrawlSchedule, CrawlScope, CrawlTarget, RunProfile, UrlSubmission
from lumacrawl.scheduling import next_occurrence, preview_occurrences
from lumacrawl.submission import act_on_target, submit_bulk, submit_url


def _has(action):
    return lambda user, request, *args, **kwargs: can(user, action)


@protected_view(permission=_has("manage_schedules"))
@require_http_methods(["GET", "POST"])
def schedules(request):
    if request.method == "POST":
        try:
            profile = RunProfile.objects.get(pk=request.POST.get("profile"), enabled=True)
            weekdays = sorted({int(day) for day in request.POST.getlist("weekdays")})
            if any(day not in range(1, 8) for day in weekdays):
                raise ValueError("Weekdays must be from 1 through 7.")
            try:
                local_time = time.fromisoformat(request.POST.get("local_time", ""))
            except ValueError as exc:
                raise ValueError("Enter a valid local time.") from exc
            schedule = CrawlSchedule(
                name=request.POST.get("name", "").strip(), profile=profile,
                timezone=request.POST.get("timezone", "Asia/Kolkata").strip(),
                weekdays=weekdays, local_time=local_time,
                created_by=request.user,
            )
            if not schedule.name:
                raise ValueError("Schedule name is required.")
            schedule.next_run_at = next_occurrence(schedule)
            schedule.full_clean()
            from django.db import transaction
            with transaction.atomic():
                schedule.save()
                audit("crawler.schedule_created", actor=request.user, target=schedule,
                      metadata={"profile": profile.slug, "timezone": schedule.timezone})
            messages.success(request, "Schedule saved.")
        except (RunProfile.DoesNotExist, ValueError, ValidationError) as exc:
            messages.error(request, str(exc))
        return redirect("accounts:schedules")
    schedules_qs = CrawlSchedule.objects.select_related("profile").filter(enabled=True)
    previews = {}
    for item in schedules_qs:
        try:
            previews[item.pk] = preview_occurrences(item, count=5)
        except ValueError:
            previews[item.pk] = []
    return render(request, "accounts/scraper/schedules.html", {
        "schedules": schedules_qs, "previews": previews.items(),
        "profiles": RunProfile.objects.filter(enabled=True),
        "weekday_choices": [(1, "Monday"), (2, "Tuesday"), (3, "Wednesday"),
                            (4, "Thursday"), (5, "Friday"), (6, "Saturday"), (7, "Sunday")],
    })


@protected_view(permission=_has("manage_crawl_scope"))
@require_http_methods(["GET", "POST"])
def crawl_scope(request):
    current = CrawlScope.current()
    if current is None:
        class DefaultScope:
            version = 1
            countries = ["IN"]
            cities = []
            categories = []
        current = DefaultScope()
    if request.method == "POST":
        countries = [v.strip() for v in request.POST.get("countries", "").split(",") if v.strip()]
        cities = [v.strip() for v in request.POST.get("cities", "").splitlines() if v.strip()]
        categories = [v.strip() for v in request.POST.get("categories", "").splitlines() if v.strip()]
        from django.db import transaction
        with transaction.atomic():
            latest = CrawlScope.objects.select_for_update().order_by("-version").first()
            if latest is None:
                latest = CrawlScope.objects.create(version=1, countries=["IN"], cities=[], categories=[])
            scope = CrawlScope.objects.create(
                version=latest.version + 1, countries=countries,
                cities=cities, categories=categories, changed_by=request.user,
            )
            audit("crawler.scope_changed", actor=request.user, target=scope,
                  metadata={"version": scope.version, "countries": countries,
                            "city_count": len(cities), "category_count": len(categories)})
        messages.success(request, f"Crawl scope saved as version {scope.version}.")
        return redirect("accounts:crawl_scope")
    history = CrawlScope.objects.select_related("changed_by")[:20]
    return render(request, "accounts/scraper/scope.html", {"scope": current, "history": history})


@protected_view(permission=_has("manage_request_rate"))
@require_http_methods(["GET", "POST"])
def request_rate(request):
    ceiling = float(settings.CRAWL_MAX_REQUESTS_PER_SECOND)
    from django.core.cache import cache
    saved = float(cache.get("crawler:requests_per_second", ceiling))
    if request.method == "POST":
        try:
            requested = float(request.POST.get("requests_per_second", ""))
            if requested <= 0:
                raise ValueError("Request rate must be greater than zero.")
            saved = min(requested, ceiling)
            cache.set("crawler:requests_per_second", saved, timeout=None)
            audit("crawler.request_rate_changed", actor=request.user,
                  metadata={"requested": requested, "saved": saved, "hard_ceiling": ceiling})
            messages.success(request, f"Rate limit saved at {saved:g} requests per second.")
        except ValueError:
            messages.error(request, "Enter a valid positive request rate.")
    return render(request, "accounts/scraper/rate.html", {"saved": saved, "ceiling": ceiling})


@protected_view(permission=_has("submit_missed_urls"))
@require_http_methods(["GET", "POST"])
def submit_urls(request):
    results = []
    if request.method == "POST":
        try:
            content = request.POST.get("bulk", "")
            if request.FILES.get("csv"):
                content = request.FILES["csv"].read().decode("utf-8-sig")
            if content.strip():
                results = submit_bulk(
                    actor=request.user, content=content,
                    declared_type=request.POST.get("declared_type", ""),
                    recrawl=request.POST.get("recrawl") == "on",
                )
            elif not request.FILES.get("csv"):
                result = submit_url(
                    actor=request.user,
                    declared_type=request.POST.get("declared_type", ""),
                    url=request.POST.get("url", ""), recrawl=request.POST.get("recrawl") == "on",
                )
                results = [{"line": 1, "submission": result, "error": result.error_message}]
        except UnicodeDecodeError:
            messages.error(request, "CSV must use UTF-8 encoding.")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        if results:
            messages.success(request, f"Processed {len(results)} submitted URL line(s).")
    return render(request, "accounts/scraper/submit.html", {
        "results": results, "types": UrlSubmission.TYPE_CHOICES,
    })


@protected_view(permission=_has("manage_queue"))
@require_http_methods(["GET", "POST"])
def queue(request):
    if request.method == "POST":
        target = get_object_or_404(CrawlTarget, pk=request.POST.get("target_id"))
        try:
            act_on_target(target=target, action=request.POST.get("action", ""), actor=request.user)
            messages.success(request, "Queue action saved.")
        except ValidationError as exc:
            messages.error(request, str(exc))
        return redirect("accounts:queue")
    targets = CrawlTarget.objects.all()
    if request.GET.get("status"):
        targets = targets.filter(status=request.GET["status"])
    if request.GET.get("kind"):
        targets = targets.filter(kind=request.GET["kind"])
    if request.GET.get("source"):
        targets = targets.filter(source=request.GET["source"])
    return render(request, "accounts/scraper/queue.html", {
        "targets": targets[:200], "statuses": CrawlTarget.STATUS_CHOICES,
        "kinds": CrawlTarget.KIND_CHOICES, "sources": CrawlTarget.SOURCE_CHOICES,
    })


@protected_view(permission=_has("run_scraper"))
@require_http_methods(["GET"])
def run_progress(request, run_id):
    run = get_object_or_404(CrawlRun, pk=run_id)
    return render(request, "accounts/scraper/_run_progress.html", {"run": run})


@protected_view(permission=lambda user: bool(user and user.is_authenticated))
@require_http_methods(["GET"])
def active_status(request):
    active_run = (
        CrawlRun.objects.filter(status=CrawlRun.STATUS_RUNNING)
        .order_by("-started_at")
        .only("id", "scope", "started_at")
        .first()
    )
    pending_count = None
    if active_run:
        pending_count = CrawlTarget.objects.filter(status=CrawlTarget.STATUS_PENDING).count()
    return render(request, "accounts/_active_scrape_pill.html", {
        "active_crawl_run": active_run,
        "active_pending_count": pending_count,
    })


@protected_view(permission=_has("manage_schedules"))
@require_http_methods(["POST"])
def toggle_schedule(request, schedule_id):
    schedule = get_object_or_404(CrawlSchedule, pk=schedule_id)
    schedule.enabled = not schedule.enabled
    if schedule.enabled and schedule.next_run_at is None:
        schedule.next_run_at = next_occurrence(schedule)
    schedule.save(update_fields=["enabled", "next_run_at"])
    audit("crawler.schedule_toggled", actor=request.user, target=schedule,
          metadata={"enabled": schedule.enabled})
    return redirect("accounts:schedules")
