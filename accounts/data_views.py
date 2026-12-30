"""Spec 004 data pages: Events, Event detail, Hosts and Host detail."""
from __future__ import annotations

import csv
import tempfile
import time
from datetime import date, timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Case, FloatField, Q, Value, When
from django.db.models.expressions import RawSQL
from django.http import FileResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.html import escape
from django.utils.safestring import mark_safe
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
    t0 = time.perf_counter()
    queryset = _filtered_events(request)
    if request.GET.get("export") in {"csv", "xlsx"}:
        columns = _selected_columns(request)
        if request.GET["export"] == "csv":
            return _csv_response(queryset, columns)
        return _xlsx_response(queryset, columns)

    query = request.GET.get("q", "").strip()
    paginator = Paginator(queryset.prefetch_related("event_hosts__host"), 50)
    page = paginator.get_page(request.GET.get("page"))

    # Safely format <mark> highlighted snippets for PostgreSQL FTS results (XSS-safe)
    if query and connection.vendor == "postgresql":
        for ev in page.object_list:
            raw_hl = getattr(ev, "raw_snippet", "") or ""
            if raw_hl:
                safe_html = escape(raw_hl).replace("__HL_S__", "<mark>").replace("__HL_E__", "</mark>")
                ev.safe_snippet = mark_safe(safe_html)

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    sort_choice = request.GET.get("sort", "") or ("relevance" if query else "newest")
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "accounts/data/events.html", {
        "page": page,
        "columns": [(key, EVENT_COLUMNS[key]) for key in _selected_columns(request)],
        "selected": _selected_columns(request),
        "all_columns": EVENT_COLUMNS.items(),
        "filters": request.GET,
        "sort_choice": sort_choice,
        "has_query": bool(query),
        "elapsed_ms": elapsed_ms,
        "total": paginator.count,
        "export_query": params.urlencode(),
    })


def _filtered_events(request):
    queryset = Event.objects.all()
    if request.GET.get("include_out_of_scope") != "1":
        queryset = queryset.filter(is_out_of_scope=False)

    now = timezone.now()
    when = request.GET.get("when", "").strip().lower()
    if when == "upcoming":
        queryset = queryset.filter(start_at__gte=now)
    elif when == "past":
        queryset = queryset.filter(start_at__lt=now)
    elif when == "week":
        queryset = queryset.filter(start_at__gte=now, start_at__lte=now + timedelta(days=7))
    elif when == "month":
        queryset = queryset.filter(start_at__gte=now, start_at__lte=now + timedelta(days=30))

    date_from = _parse_date(request.GET.get("date_from"))
    date_to = _parse_date(request.GET.get("date_to"))
    if date_from:
        queryset = queryset.filter(start_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(start_at__date__lte=date_to)

    city = request.GET.get("city", "").strip()
    if city:
        queryset = queryset.filter(city__icontains=city)

    country = request.GET.get("country", "").strip().upper()
    if country:
        queryset = queryset.filter(country__iexact=country)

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

    desc_filter = request.GET.get("desc", "").strip().lower()
    if desc_filter == "yes":
        queryset = queryset.exclude(description="")
    elif desc_filter == "no":
        queryset = queryset.filter(description="")

    via = request.GET.get("via", "")
    if via:
        queryset = queryset.filter(discovered_via=via)

    query = request.GET.get("q", "").strip()
    sort_choice = request.GET.get("sort", "").strip().lower() or ("relevance" if query else "newest")

    if query:
        if connection.vendor == "postgresql":
            has_operators = ('"' in query) or any(t.startswith("-") and len(t) > 1 for t in query.split()) or (" OR " in query)
            host_match_ids = (
                EventHost.objects.filter(
                    Q(host__name__icontains=query) | Q(host__slug__icontains=query)
                )
                .values_list("event_id", flat=True)
            )
            primary_qs = queryset.filter(
                Q(id__in=RawSQL(
                    "SELECT id FROM public.lumacrawl_event WHERE search_vector @@ websearch_to_tsquery('english', %s)",
                    (query,),
                ))
                | Q(venue_name__icontains=query)
                | Q(id__in=host_match_ids)
            )
            # Only fall back to trigram fuzzy matching if strict FTS/host search finds nothing
            if not has_operators and not primary_qs.exists():
                queryset = queryset.filter(
                    Q(id__in=RawSQL(
                        "SELECT id FROM public.lumacrawl_event WHERE similarity(COALESCE(name, ''), %s) >= 0.3",
                        (query,),
                    ))
                    | Q(id__in=RawSQL(
                        "SELECT id FROM public.lumacrawl_event WHERE similarity(COALESCE(city, ''), %s) >= 0.38",
                        (query,),
                    ))
                )
            else:
                queryset = primary_qs

            queryset = queryset.annotate(
                search_score=RawSQL(
                    "(ts_rank_cd(search_vector, websearch_to_tsquery('english', %s), 32) * 3.0 "
                    "+ CASE WHEN lower(COALESCE(name, '')) LIKE lower(%s) THEN 2.0 ELSE 0.0 END "
                    "+ similarity(COALESCE(name, ''), %s) * 1.5)",
                    (query, f"%{query}%", query),
                    output_field=FloatField(),
                ),
                raw_snippet=RawSQL(
                    "CASE WHEN description != '' AND search_vector @@ websearch_to_tsquery('english', %s) "
                    "THEN ts_headline('english', description, websearch_to_tsquery('english', %s), "
                    "'StartSel=__HL_S__, StopSel=__HL_E__, MaxFragments=1, MaxWords=24, MinWords=8') "
                    "ELSE '' END",
                    (query, query),
                ),
            )
        else:
            # SQLite fallback: tokenized multi-word AND matching across key fields + hosts
            tokens = [tok for tok in query.split() if tok]
            for tok in tokens:
                queryset = queryset.filter(
                    Q(name__icontains=tok)
                    | Q(description__icontains=tok)
                    | Q(city__icontains=tok)
                    | Q(venue_name__icontains=tok)
                    | Q(slug__icontains=tok)
                    | Q(country__icontains=tok)
                    | Q(event_hosts__host__name__icontains=tok)
                )
            queryset = queryset.distinct().annotate(search_score=Value(1.0, output_field=FloatField()))

    if sort_choice == "relevance" and query:
        return queryset.order_by("-search_score", "-start_at", "id")
    if sort_choice == "upcoming":
        return queryset.annotate(
            _is_past=Case(When(start_at__gte=now, then=Value(0)), default=Value(1))
        ).order_by("_is_past", "start_at", "id")
    if sort_choice == "oldest":
        return queryset.order_by("start_at", "id")
    if sort_choice == "title":
        return queryset.order_by("name", "id")
    return queryset.order_by("-start_at", "id")


def _parse_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _selected_columns(request):
    raw_list = request.GET.getlist("columns")
    if not raw_list:
        return DEFAULT_EVENT_COLUMNS
    chosen = []
    for item in raw_list:
        for name in item.split(","):
            name = name.strip()
            if name in EVENT_COLUMNS and name not in chosen:
                chosen.append(name)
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
