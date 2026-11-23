"""Spec 004 data pages: Events, Event detail, Hosts and Host detail."""
from __future__ import annotations

import csv
import tempfile
from datetime import date

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.permissions import can
from accounts.services import audit
from accounts_access import protected_view
from crawler.urls import calendar_url, canonicalise, host_url
from lumacrawl.models import CrawlTarget, Event, EventHost, Host

EVENT_COLUMNS = {
    "name": "Event",
    "start_at": "Starts",
    "city": "City",
    "country": "Country",
    "hosts": "Hosts",
    "is_free": "Price",
    "discovered_via": "Found via",
    "is_partial": "Status",
}
DEFAULT_EVENT_COLUMNS = list(EVENT_COLUMNS)


def _has(action):
    return lambda user, request, *args, **kwargs: can(user, action)


@protected_view(permission=_has("browse_events_hosts"))
def events(request):
    queryset = _filtered_events(request)
    if request.GET.get("export") in {"csv", "xlsx"}:
        columns = _selected_columns(request)
        if request.GET["export"] == "csv":
            return _csv_response(queryset, columns)
        return _xlsx_response(queryset, columns)

    paginator = Paginator(queryset.prefetch_related("event_hosts__host"), 50)
    page = paginator.get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "accounts/data/events.html", {
        "page": page,
        "columns": [(key, EVENT_COLUMNS[key]) for key in _selected_columns(request)],
        "selected": _selected_columns(request),
        "all_columns": EVENT_COLUMNS.items(),
        "filters": request.GET,
        "total": paginator.count,
        "export_query": params.urlencode(),
    })


def _filtered_events(request):
    queryset = Event.objects.all()
    if request.GET.get("include_out_of_scope") != "1":
        queryset = queryset.filter(is_out_of_scope=False)
    query = request.GET.get("q", "").strip()
    if query:
        queryset = queryset.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(city__icontains=query)
            | Q(slug__icontains=query)
        )
    date_from = _parse_date(request.GET.get("date_from"))
    date_to = _parse_date(request.GET.get("date_to"))
    if date_from:
        queryset = queryset.filter(start_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(start_at__date__lte=date_to)
    city = request.GET.get("city", "").strip()
    if city:
        queryset = queryset.filter(city__icontains=city)
    category = request.GET.get("category", "").strip()
    if category:
        queryset = queryset.filter(categories__icontains=category)
    host_id = request.GET.get("host", "").strip()
    if host_id.isdigit():
        queryset = queryset.filter(event_hosts__host_id=int(host_id)).distinct()
    price = request.GET.get("price", "")
    if price == "free":
        queryset = queryset.filter(is_free=True)
    elif price == "paid":
        queryset = queryset.filter(is_free=False)
    via = request.GET.get("via", "")
    if via:
        queryset = queryset.filter(discovered_via=via)
    return queryset.order_by("-start_at", "id")


def _parse_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _selected_columns(request):
    raw = request.GET.get("columns", "")
    if not raw:
        return DEFAULT_EVENT_COLUMNS
    chosen = [name for name in raw.split(",") if name in EVENT_COLUMNS]
    return chosen or DEFAULT_EVENT_COLUMNS


def _event_row(event, columns):
    hosts = ", ".join(
        link.host.name or link.host.slug for link in event.event_hosts.all()
    )
    values = {
        "name": event.name,
        "start_at": event.start_at.isoformat() if event.start_at else "",
        "city": event.city,
        "country": event.country,
        "hosts": hosts,
        "is_free": "" if event.is_free is None else ("Free" if event.is_free else "Paid"),
        "discovered_via": event.discovered_via,
        "is_partial": "Partial" if event.is_partial else "Complete",
    }
    return [values[name] for name in columns]


def _event_queryset_for_export(queryset):
    return queryset.prefetch_related("event_hosts__host")


def _csv_response(queryset, columns):
    class Echo:
        def write(self, value):
            return value

    writer = csv.writer(Echo())

    def rows():
        yield writer.writerow([EVENT_COLUMNS[name] for name in columns])
        for event in _event_queryset_for_export(queryset).iterator(chunk_size=1000):
            yield writer.writerow(_event_row(event, columns))

    return StreamingHttpResponse(rows(), content_type="text/csv")


def _xlsx_response(queryset, columns):
    from openpyxl import Workbook

    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("Events")
    sheet.append([EVENT_COLUMNS[name] for name in columns])
    for event in _event_queryset_for_export(queryset).iterator(chunk_size=1000):
        sheet.append(_event_row(event, columns))
    handle = tempfile.TemporaryFile()
    workbook.save(handle)
    handle.seek(0)
    return FileResponse(
        handle, as_attachment=True, filename="events.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@protected_view(permission=_has("browse_events_hosts"))
def event_detail(request, event_id):
    event = get_object_or_404(
        Event.objects.prefetch_related("event_hosts__host", "snapshots"), pk=event_id
    )
    from accounts.permissions import ROLE_ADMIN, ROLE_SCRAPER_OPERATOR

    is_operator = bool(
        request.user.groups.filter(name__in=[ROLE_ADMIN, ROLE_SCRAPER_OPERATOR]).exists()
    )
    return render(request, "accounts/data/event_detail.html", {
        "event": event,
        "host_links": event.event_hosts.select_related("host"),
        "snapshots": event.snapshots.all()[:20],
        "can_see_raw": is_operator,
        "raw_json": event.raw_json if is_operator else {},
    })


@protected_view(permission=_has("browse_events_hosts"))
def hosts(request):
    queryset = Host.objects.all()
    query = request.GET.get("q", "").strip()
    if query:
        queryset = queryset.filter(
            Q(name__icontains=query) | Q(slug__icontains=query) | Q(luma_id__icontains=query)
        )
    kind = request.GET.get("kind", "")
    if kind in {Host.KIND_USER, Host.KIND_CALENDAR}:
        queryset = queryset.filter(kind=kind)
    sweep = request.GET.get("sweep", "")
    if sweep == "complete":
        queryset = queryset.filter(past_events_complete=True)
    elif sweep == "incomplete":
        queryset = queryset.filter(past_events_complete=False)
    opted_out = request.GET.get("opted_out", "")
    if opted_out == "yes":
        queryset = queryset.filter(opted_out=True)
    elif opted_out == "no":
        queryset = queryset.filter(opted_out=False)
    queryset = queryset.order_by("-yield_score", "-last_crawled_at", "id")
    paginator = Paginator(queryset, 50)
    page = paginator.get_page(request.GET.get("page"))
    return render(request, "accounts/data/hosts.html", {
        "page": page,
        "filters": request.GET,
        "total": paginator.count,
        "can_resweep": can(request.user, "run_scraper"),
    })


@protected_view(permission=_has("browse_events_hosts"))
def host_detail(request, host_id):
    host = get_object_or_404(Host, pk=host_id)
    links = (
        EventHost.objects.filter(host=host)
        .select_related("event")
        .order_by("-event__start_at")
    )
    now = timezone.now()
    upcoming = [link.event for link in links if link.event.start_at and link.event.start_at >= now]
    past = [link.event for link in links if not link.event.start_at or link.event.start_at < now]
    return render(request, "accounts/data/host_detail.html", {
        "host": host,
        "upcoming": upcoming,
        "past": past,
        "can_resweep": can(request.user, "run_scraper"),
        "can_opt_out": can(request.user, "opt_out_hosts"),
    })


@protected_view(permission=_has("run_scraper"))
@require_POST
def resweep_host(request, host_id):
    host = get_object_or_404(Host, pk=host_id)
    if host.excluded or host.opted_out:
        messages.error(request, "This host has opted out; re-sweep is blocked.")
        return redirect("accounts:host_detail", host_id=host.pk)

    targets = _host_targets(host)
    for url, kind, luma_id in targets:
        target, created = CrawlTarget.objects.get_or_create(
            url=url,
            defaults={
                "kind": kind,
                "source": CrawlTarget.SOURCE_DISCOVERED,
                "luma_id": luma_id,
                "country": "",
                "status": CrawlTarget.STATUS_PENDING,
                "priority": 90,
                "depth": 0,
            },
        )
        if not created and target.status in {
            CrawlTarget.STATUS_DONE, CrawlTarget.STATUS_FAILED, CrawlTarget.STATUS_BLOCKED,
        }:
            CrawlTarget.objects.filter(pk=target.pk).update(
                status=CrawlTarget.STATUS_PENDING,
                next_attempt_at=None,
                attempts=0,
                priority=90,
            )
    audit(
        "host.resweep_requested", actor=request.user, target=host,
        metadata={"targets": [item[0] for item in targets]},
    )
    messages.success(request, "Re-sweep queued. Incomplete routes run before re-crawls.")
    return redirect("accounts:host_detail", host_id=host.pk)


def _host_targets(host):
    targets = []
    if host.kind == Host.KIND_CALENDAR:
        targets.append(_calendar_target(host))
    else:
        targets.append((
            canonicalise(host_url(host.slug)) if host.slug else canonicalise(
                f"https://luma.com/user/{host.luma_id}"
            ),
            CrawlTarget.KIND_HOST_PROFILE,
            host.luma_id,
        ))
        if host.personal_calendar_id:
            targets.append(_calendar_target(host.personal_calendar))
    return [item for item in targets if item[0]]


def _calendar_target(host):
    if host.slug:
        url = canonicalise(calendar_url(host.slug))
    else:
        url = canonicalise(f"https://luma.com/calendar/{host.luma_id}")
    return (url, CrawlTarget.KIND_HOST_CALENDAR, host.luma_id)
