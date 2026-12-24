"""
crawler/spiders/luma.py
-----------------------
Main Luma crawler spider.
"""
from __future__ import annotations
import json
import logging
from datetime import timedelta

import scrapy
from django.db import models
from scrapy import signals
from scrapy.exceptions import CloseSpider, DontCloseSpider

from crawler.items import EventItem, HostItem, FrontierItem
from crawler.parsers.next_data import (
    extract_next_data, extract_open_graph, extract_ld_json, extract_spark_description, observe_paths,
)
from crawler.parsers.event import parse_event
from crawler.parsers.host import parse_host, parse_calendar
from crawler.parsers.discover import parse_discover, parse_paginated_events_api, parse_city_page
from crawler.parsers.sweep import parse_sweep_response
from crawler.urls import (
    canonicalise, classify_page, normalize_country,
    PAGE_KIND_DISCOVER, PAGE_KIND_CITY, PAGE_KIND_CATEGORY,
    PAGE_KIND_EVENT, PAGE_KIND_HOST, PAGE_KIND_CALENDAR,
    paginated_events_api_url, event_url, host_url, calendar_url, host_sweep_api_url,
)
from crawler.learning import (
    observe_schema_paths, check_schema_drift, raise_parser_health_failure,
    update_host_yield_score,
    set_recrawl_after, log_saturation,
)

logger = logging.getLogger(__name__)

EXPECTED_PATHS = {
    # Real Luma structure (confirmed Nov 2026): all pages use initialData
    PAGE_KIND_EVENT: ["props.pageProps.initialData", "props.pageProps.initialData.kind", "props.pageProps.initialData.data.api_id"],
    PAGE_KIND_HOST: ["props.pageProps.initialData", "props.pageProps.initialData.user"],
    PAGE_KIND_CALENDAR: ["props.pageProps.initialData", "props.pageProps.initialData.kind"],
    PAGE_KIND_DISCOVER: ["props.pageProps.initialData", "props.pageProps.initialData.places"],
    PAGE_KIND_CITY: ["props.pageProps.initialData", "props.pageProps.initialData.kind"],
}


class LumaSpider(scrapy.Spider):
    name = "luma"
    allowed_domains = ["luma.com", "lu.ma", "api.luma.com"]
    custom_settings = {
        "ROBOTSTXT_OBEY": True,
    }

    def __init__(
        self,
        max_depth=10,
        max_pages=0,
        city="",
        only="",
        dry_run=False,
        crawl_run_id=None,
        event_cap=0,
        request_budget=0,
        snowball_country="",
        snowball_region="",
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.max_depth = int(max_depth)
        self.max_pages = int(max_pages)
        self.event_cap = int(event_cap) if event_cap else 0
        self.request_budget = int(request_budget) if request_budget else 0
        self.city_filter = str(city)
        self.only_filter = str(only)
        self.dry_run = str(dry_run).lower() in ("true", "1", "yes")
        self.crawl_run_id = int(crawl_run_id) if crawl_run_id else None
        snowball_c = str(snowball_country or kwargs.get("snowball_countries", ""))
        self.snowball_countries = [c.strip().upper() for c in snowball_c.split(",") if c.strip()]
        snowball_r = str(snowball_region or kwargs.get("snowball_regions", ""))
        self.snowball_regions = [r.strip().lower() for r in snowball_r.split(",") if r.strip()]
        self.pagination_limit = int(kwargs.get("pagination_limit", 100))
        self.per_calendar_page_cap = int(kwargs.get("per_calendar_page_cap", 0))
        self.per_profile_page_cap = int(kwargs.get("per_profile_page_cap", 0))
        from django.conf import settings
        scope_arg = str(kwargs.get("scope") or getattr(settings, "CRAWLER_SCOPE", "IN")).strip().upper()
        self.scope = "ALL" if scope_arg == "ALL" else "IN"
        self._scope_countries = ["IN"] if self.scope == "IN" else []
        rule_arg = str(kwargs.get("online_event_rule") or getattr(settings, "CRAWLER_ONLINE_EVENT_RULE", "strict")).strip().lower()
        self.online_event_rule = "host_based" if rule_arg == "host_based" else "strict"
        self._pages_fetched = 0
        self._requests_issued = 0
        self._new_events = 0
        self._changed_events = 0
        self._cancelled_events = 0
        self._new_hosts = 0
        self._truncated_items = 0
        self._dropped_items = 0
        self._pipeline_counting = False
        self._seen_new_event_ids = set()
        self._seen_updated_event_ids = set()
        self._control_poll_scheduled = False
        self._upcoming_yielded = False
        self._upcoming_seen_ids = {}
        self._scope_cities = []
        self._scope_categories = []
        import collections
        self._pages_per_calendar = collections.Counter()
        self._pages_per_profile = collections.Counter()

    def _touch_heartbeat(self):
        """Update run heartbeat in real-time on every request, flushing stats every 10 pages."""
        if self.crawl_run_id:
            from django.utils import timezone
            from lumacrawl.models import CrawlRun
            if self._pages_fetched and self._pages_fetched % 10 == 0:
                self._finish_crawl_run()
            else:
                CrawlRun.objects.filter(pk=self.crawl_run_id, active_slot=1).update(heartbeat_at=timezone.now())

    @classmethod
    def from_crawler(cls, crawler, *args, **kwargs):
        spider = super().from_crawler(crawler, *args, **kwargs)
        crawler.signals.connect(spider.spider_idle, signal=signals.spider_idle)
        crawler.signals.connect(spider.spider_closed, signal=signals.spider_closed)
        return spider

    def start_requests(self):
        self._recover_stale_targets()
        yield from self._claim_and_yield_batch()

    def spider_idle(self, spider):
        state = self._read_run_control()
        if state == "stopped":
            raise CloseSpider("operator_stopped")
        if state == "paused":
            self._schedule_control_poll()
            raise DontCloseSpider
        requests = list(self._claim_and_yield_batch())
        if requests:
            for req in requests:
                self.crawler.engine.crawl(req)
            raise DontCloseSpider
        else:
            logger.info("LumaSpider: frontier exhausted")
            raise CloseSpider("frontier_exhausted")

    def _read_run_control(self):
        if not self.crawl_run_id:
            return "running"
        from django.utils import timezone
        from lumacrawl.models import CrawlControl, CrawlRun

        control = CrawlControl.objects.filter(pk=1).only("state").first()
        CrawlRun.objects.filter(pk=self.crawl_run_id, active_slot=1).update(heartbeat_at=timezone.now())
        return control.state if control else "stopped"

    def _schedule_control_poll(self):
        if self._control_poll_scheduled:
            return
        from twisted.internet import reactor

        self._control_poll_scheduled = True
        reactor.callLater(1, self._wake_from_control)

    def _wake_from_control(self):
        self._control_poll_scheduled = False
        state = self._read_run_control()
        if state == "paused":
            self._schedule_control_poll()
            return
        if state == "stopped":
            self.crawler.engine.close_spider(self, reason="operator_stopped")
            return
        requests = list(self._claim_and_yield_batch())
        if requests:
            for request in requests:
                self.crawler.engine.crawl(request)
        else:
            self.crawler.engine.close_spider(self, reason="frontier_exhausted")

    def spider_closed(self, spider, reason):
        self._finish_crawl_run()
        from lumacrawl.models import CrawlTarget
        release_qs = CrawlTarget.objects.filter(status=CrawlTarget.STATUS_IN_PROGRESS)
        if self.only_filter == "event_pages":
            release_qs = release_qs.filter(kind=CrawlTarget.KIND_EVENT)
        elif self.only_filter == "hosts":
            release_qs = release_qs.filter(kind__in=(
                CrawlTarget.KIND_HOST_PROFILE, CrawlTarget.KIND_HOST_CALENDAR, CrawlTarget.KIND_CALENDAR,
            ))
        elif self.only_filter == "backfill":
            release_qs = release_qs.filter(kind__in=(
                CrawlTarget.KIND_CALENDAR_HISTORY, CrawlTarget.KIND_PROFILE_HISTORY,
            ))
        elif self.only_filter == "profiles":
            release_qs = release_qs.filter(kind=CrawlTarget.KIND_PROFILE_HISTORY)
        elif self.only_filter in ("calendars", "calendar_history"):
            release_qs = release_qs.filter(kind=CrawlTarget.KIND_CALENDAR_HISTORY)
        elif self.only_filter == "manual_queue":
            release_qs = release_qs.filter(source=CrawlTarget.SOURCE_MANUAL)
        released = release_qs.update(status=CrawlTarget.STATUS_PENDING)
        if released:
            logger.info("spider_closed (%s): automatically released %d claimed in_progress targets back to pending", reason, released)
        logger.info(
            "LumaSpider closed. reason=%s pages=%d events_new=%d events_updated=%d events_cancelled=%d hosts=%d",
            reason, self._pages_fetched, self._new_events, self._changed_events, self._cancelled_events, self._new_hosts,
        )

    # ── Frontier management ────────────────────────────────────────────────

    def _yield_upcoming_requests(self):
        """Yield requests for upcoming calendars (next 60 days) and events starting within 14 days."""
        from django.utils import timezone
        from lumacrawl.models import Event

        now = timezone.now()
        cal_ids = list(
            Event.objects.filter(
                start_at__gte=now,
                start_at__lte=now + timedelta(days=60),
                calendar__isnull=False,
                is_out_of_scope=False,
                is_removed=False,
            )
            .exclude(calendar__is_restricted=True)
            .exclude(calendar__excluded=True)
            .exclude(calendar__opted_out=True)
            .values_list("calendar__luma_id", flat=True)
            .order_by()
            .distinct()
        )
        for cal_id in cal_ids:
            if self.request_budget and self._requests_issued >= self.request_budget:
                logger.info("request_budget=%d reached during upcoming calendar queuing", self.request_budget)
                return
            self._requests_issued += 1
            yield scrapy.Request(
                url=host_sweep_api_url("calendar", cal_id, "future", limit=self.pagination_limit),
                callback=self.parse,
                errback=self._on_upcoming_error,
                dont_filter=True,
                meta={
                    "sweep_route": "calendar",
                    "sweep_api_id": cal_id,
                    "sweep_period": "future",
                    "sweep_page": 1,
                    "is_backfilled": False,
                    "source_url": f"https://lu.ma/{cal_id}",
                    "depth": 1,
                    "upcoming_mode": True,
                },
            )

        events_14d = list(
            Event.objects.filter(
                start_at__gte=now,
                start_at__lte=now + timedelta(days=14),
                is_out_of_scope=False,
                is_removed=False,
            )
            .exclude(url="")
            .order_by("start_at")
            .only("id", "luma_id", "url")
        )
        for ev in events_14d:
            if self.request_budget and self._requests_issued >= self.request_budget:
                logger.info("request_budget=%d reached during upcoming 14-day event queuing", self.request_budget)
                return
            req_url = ev.url if ev.url.startswith(("http://", "https://")) else event_url(ev.url.lstrip("/"))
            self._requests_issued += 1
            yield scrapy.Request(
                url=req_url,
                callback=self.parse,
                errback=self._on_upcoming_error,
                dont_filter=True,
                meta={
                    "upcoming_event_id": ev.pk,
                    "upcoming_event_luma_id": ev.luma_id,
                    "upcoming_mode": True,
                    "depth": 1,
                },
            )

        # C) Drain up to 30 pending calendar_history targets per nightly run
        from lumacrawl.models import CrawlTarget, Host
        completed_host_ids = set(
            Host.objects.filter(past_events_complete=True).values_list("luma_id", flat=True)
        )
        restricted_or_excluded_ids = set(
            Host.objects.filter(
                models.Q(is_restricted=True) | models.Q(excluded=True) | models.Q(opted_out=True)
            ).values_list("luma_id", flat=True)
        )
        cal_hist_qs = (
            CrawlTarget.objects.filter(
                kind=CrawlTarget.KIND_CALENDAR_HISTORY,
                status=CrawlTarget.STATUS_PENDING,
            )
            .filter(models.Q(next_attempt_at__isnull=True) | models.Q(next_attempt_at__lte=now))
            .exclude(luma_id__in=restricted_or_excluded_ids | completed_host_ids)
            .order_by("priority", "id")[:30]
        )
        for target in cal_hist_qs:
            if self.request_budget and self._requests_issued >= self.request_budget:
                logger.info("request_budget=%d reached during upcoming calendar_history drain", self.request_budget)
                return
            claimed = CrawlTarget.objects.filter(pk=target.pk, status=CrawlTarget.STATUS_PENDING).update(
                status=CrawlTarget.STATUS_IN_PROGRESS
            )
            if not claimed:
                continue
            self._requests_issued += 1
            yield self._build_sweep_history_request(target)

    def _build_sweep_history_request(self, target):
        """Build a Scrapy request for a calendar_history or profile_history target."""
        from lumacrawl.models import CrawlTarget

        route = "calendar" if target.kind == CrawlTarget.KIND_CALENDAR_HISTORY else "profile"
        api_id = target.luma_id or ""
        period = "past"
        req_url = host_sweep_api_url(route, api_id, period, cursor=target.cursor or None, limit=self.pagination_limit)
        if route == "calendar":
            self._pages_per_calendar[api_id] += 1
        return scrapy.Request(
            url=req_url,
            callback=self.parse,
            errback=self.errback,
            meta={
                "target_id": target.id,
                "target_kind": target.kind,
                "target_luma_id": target.luma_id,
                "target_depth": target.depth,
                "target_url": target.url,
                "source_url": target.url,
                "depth": target.depth,
                "sweep_route": route,
                "sweep_api_id": api_id,
                "sweep_host_luma_id": api_id,
                "sweep_period": period,
                "pagination_cursor": target.cursor or "",
                "cursor_resets": target.cursor_resets,
                "is_backfilled": True,
                "is_cursor_pagination": bool(target.cursor),
                "sweep_page": self._pages_per_calendar.get(api_id, 1),
            },
            dont_filter=True,
        )

    def _on_upcoming_error(self, failure):
        from scrapy.spidermiddlewares.httperror import HttpError
        from lumacrawl.models import Event, Host

        request = getattr(failure, "request", None) or getattr(getattr(failure.value, "response", None), "request", None)
        if failure.check(HttpError):
            response = failure.value.response
            status = getattr(response, "status", None)
            if status in (404, 410):
                event_id = request.meta.get("upcoming_event_id")
                if event_id:
                    updated = Event.objects.filter(pk=event_id, is_removed=False).update(is_removed=True)
                    if updated:
                        self._cancelled_events += 1
                    logger.info("Upcoming event %s returned HTTP %s; marked is_removed=True", event_id, status)
                return
            if status in (401, 403):
                cal_id = request.meta.get("sweep_api_id")
                if cal_id:
                    Host.objects.filter(luma_id=cal_id).update(is_restricted=True)
                return
        logger.warning("Upcoming refresh request failed: %s — %s", request.url, failure.getErrorMessage())

    def _recover_stale_targets(self):
        from django.conf import settings
        from django.utils import timezone
        from lumacrawl.models import CrawlTarget

        threshold = int(getattr(settings, "STALE_THRESHOLD_MINUTES", 15))
        cutoff = timezone.now() - timedelta(minutes=threshold)
        count = CrawlTarget.objects.filter(
            status=CrawlTarget.STATUS_IN_PROGRESS,
            last_crawled_at__lt=cutoff,
        ).update(status=CrawlTarget.STATUS_PENDING)
        if count:
            logger.info("Recovered %d stale in_progress targets", count)

    def _claim_and_yield_batch(self):
        from django.conf import settings
        from django.utils import timezone
        from lumacrawl.models import CrawlControl, CrawlRun, CrawlTarget

        if self.crawl_run_id:
            control = CrawlControl.objects.filter(pk=1).only("state").first()
            CrawlRun.objects.filter(pk=self.crawl_run_id, active_slot=1).update(heartbeat_at=timezone.now())
            if not control or control.state != CrawlControl.STATE_RUNNING:
                return

        if self.max_pages and self._pages_fetched >= self.max_pages:
            logger.info("max_pages=%d reached, stopping", self.max_pages)
            return

        if self.event_cap and self._new_events >= self.event_cap:
            logger.info("event_cap=%d reached, stopping", self.event_cap)
            return

        if self.request_budget and self._requests_issued >= self.request_budget:
            logger.info("request_budget=%d reached, stopping", self.request_budget)
            return

        if self.only_filter == "upcoming":
            if not self._upcoming_yielded:
                self._upcoming_yielded = True
                yield from self._yield_upcoming_requests()
            return

        from lumacrawl.models import Host
        completed_host_ids = set(
            Host.objects.filter(past_events_complete=True).values_list("luma_id", flat=True)
        )
        restricted_or_excluded_ids = set(
            Host.objects.filter(
                models.Q(is_restricted=True) | models.Q(excluded=True) | models.Q(opted_out=True)
            ).values_list("luma_id", flat=True)
        )

        batch_size = int(getattr(settings, "FRONTIER_BATCH_SIZE", 50))
        now = timezone.now()

        target_query = (
            CrawlTarget.objects.filter(
                status=CrawlTarget.STATUS_PENDING,
            ).filter(
                models.Q(next_attempt_at__isnull=True) | models.Q(next_attempt_at__lte=now)
            )
        )
        if restricted_or_excluded_ids:
            target_query = target_query.exclude(luma_id__in=restricted_or_excluded_ids)
        if completed_host_ids:
            target_query = target_query.exclude(
                kind__in=(CrawlTarget.KIND_CALENDAR_HISTORY, CrawlTarget.KIND_PROFILE_HISTORY),
                luma_id__in=completed_host_ids,
            )

        target_query = (
            target_query.filter(
                ~models.Q(kind=CrawlTarget.KIND_EVENT) |
                (
                    models.Q(kind=CrawlTarget.KIND_EVENT) & (
                        models.Q(country__iexact="IN") |
                        models.Q(country__iexact="India") |
                        models.Q(country__iexact="Bharat") |
                        models.Q(country="भारत")
                    )
                )
            ).filter(
                ~models.Q(kind=CrawlTarget.KIND_SEED) |
                models.Q(kind=CrawlTarget.KIND_SEED, url="https://luma.com/discover")
            ).filter(
                ~models.Q(kind=CrawlTarget.KIND_CITY) |
                models.Q(kind=CrawlTarget.KIND_CITY, country__iexact="IN")
            ).filter(
                ~models.Q(kind=CrawlTarget.KIND_CATEGORY) |
                models.Q(kind=CrawlTarget.KIND_CATEGORY, country__iexact="IN")
            ).filter(
                ~models.Q(kind__in=(CrawlTarget.KIND_HOST_PROFILE, CrawlTarget.KIND_HOST_CALENDAR)) |
                models.Q(kind__in=(CrawlTarget.KIND_HOST_PROFILE, CrawlTarget.KIND_HOST_CALENDAR), country__in=("IN", "India", "Bharat", "भारत")) |
                models.Q(kind__in=(CrawlTarget.KIND_HOST_PROFILE, CrawlTarget.KIND_HOST_CALENDAR),
                         discovered_from__kind=CrawlTarget.KIND_EVENT,
                         discovered_from__country__in=("IN", "India", "Bharat", "भारत"))
            ).order_by("-priority", "depth", "id")
        )

        # The stored default is the existing India-only crawler boundary. Scope
        # is read at each claim so an operator's change takes effect promptly.
        if self.crawl_run_id:
            from lumacrawl.models import CrawlScope

            scope = CrawlScope.current()
            countries = list(scope.countries if scope else ["IN"])
            self._scope_countries = countries
            aliases = {str(value).strip().casefold() for value in countries}
            country_aliases = set(aliases)
            if aliases & {"in", "india", "bharat", "भारत"}:
                country_aliases |= {"in", "india", "bharat", "भारत"}
            if countries:
                country_q = models.Q(country__iexact="")
                for alias in country_aliases:
                    country_q |= models.Q(country__iexact=alias)
                target_query = target_query.filter(
                    ~models.Q(kind=CrawlTarget.KIND_EVENT) | country_q
                ).filter(
                    ~models.Q(kind__in=(CrawlTarget.KIND_HOST_PROFILE, CrawlTarget.KIND_HOST_CALENDAR))
                    | country_q
                    | models.Q(discovered_from__kind=CrawlTarget.KIND_EVENT, discovered_from__country__in=list(country_aliases))
                )
            allowed_cities = {str(value).strip().casefold() for value in (scope.cities if scope else []) if str(value).strip()}
            self._scope_cities = list(allowed_cities)
            allowed_categories = {str(value).strip().casefold() for value in (scope.categories if scope else []) if str(value).strip()}
            self._scope_categories = list(allowed_categories)

        if self.only_filter == "events":
            target_query = target_query.filter(kind__in=(
                CrawlTarget.KIND_EVENT, CrawlTarget.KIND_SEED, CrawlTarget.KIND_CITY,
                CrawlTarget.KIND_CATEGORY,
            ))
        elif self.only_filter == "event_pages":
            target_query = target_query.filter(
                kind=CrawlTarget.KIND_EVENT,
                url__startswith="https://",
            )
        elif self.only_filter == "hosts":
            target_query = target_query.filter(kind__in=(
                CrawlTarget.KIND_HOST_PROFILE,
                CrawlTarget.KIND_HOST_CALENDAR,
                CrawlTarget.KIND_CALENDAR,
            ))
        elif self.only_filter == "backfill":
            target_query = target_query.filter(kind__in=(
                CrawlTarget.KIND_CALENDAR_HISTORY,
                CrawlTarget.KIND_PROFILE_HISTORY,
            ))
        elif self.only_filter == "profiles":
            target_query = target_query.filter(kind=CrawlTarget.KIND_PROFILE_HISTORY)
        elif self.only_filter in ("calendars", "calendar_history"):
            target_query = target_query.filter(kind=CrawlTarget.KIND_CALENDAR_HISTORY)
        elif self.only_filter == "manual_queue":
            target_query = target_query.filter(source=CrawlTarget.SOURCE_MANUAL)

        if self.per_calendar_page_cap:
            capped_cal_ids = [cid for cid, count in self._pages_per_calendar.items() if count >= self.per_calendar_page_cap]
            if capped_cal_ids:
                target_query = target_query.exclude(kind=CrawlTarget.KIND_CALENDAR_HISTORY, luma_id__in=capped_cal_ids)

        if self.per_profile_page_cap:
            capped_prof_ids = [pid for pid, count in self._pages_per_profile.items() if count >= self.per_profile_page_cap]
            if capped_prof_ids:
                target_query = target_query.exclude(kind=CrawlTarget.KIND_PROFILE_HISTORY, luma_id__in=capped_prof_ids)

        backfill_kinds = (CrawlTarget.KIND_CALENDAR_HISTORY, CrawlTarget.KIND_PROFILE_HISTORY)
        backfill_target_query = target_query.filter(kind__in=backfill_kinds).order_by(
            models.Case(
                models.When(kind=CrawlTarget.KIND_CALENDAR_HISTORY, then=0),
                models.When(kind=CrawlTarget.KIND_PROFILE_HISTORY, then=1),
                default=2,
            ),
            "-priority",
            "depth",
            "id",
        )
        live_target_query = target_query.exclude(kind__in=backfill_kinds)

        # Anti-starvation 20% batch share: guaranteed slots for backfill when backfill targets exist
        from django.db import connection, transaction
        use_skip_locked = getattr(connection.features, "has_select_for_update_skip_locked", False)
        backfill_share = max(1, int(batch_size * 0.20))

        with transaction.atomic():
            if use_skip_locked:
                backfill_targets = list(backfill_target_query.select_for_update(skip_locked=True, of=("self",))[:backfill_share])
            else:
                backfill_targets = list(backfill_target_query[:backfill_share])
            remaining_slots = batch_size - len(backfill_targets)
            if use_skip_locked:
                live_targets = list(live_target_query.select_for_update(skip_locked=True, of=("self",))[:remaining_slots])
            else:
                live_targets = list(live_target_query[:remaining_slots])

            if len(live_targets) < remaining_slots:
                extra_qs = backfill_target_query.exclude(id__in=[t.id for t in backfill_targets])
                if use_skip_locked:
                    extra_qs = extra_qs.select_for_update(skip_locked=True, of=("self",))
                backfill_targets.extend(list(extra_qs[: remaining_slots - len(live_targets)]))

            targets = live_targets + backfill_targets
            if not targets:
                return

            ids = [t.id for t in targets]
            CrawlTarget.objects.filter(id__in=ids).update(
                status=CrawlTarget.STATUS_IN_PROGRESS,
                last_crawled_at=now,
            )

        for target in targets:
            if self.dry_run:
                logger.info("[DRY RUN] Would fetch: %s", target.url)
                CrawlTarget.objects.filter(id=target.id).update(status=CrawlTarget.STATUS_DONE)
                continue

            if self.request_budget and self._requests_issued >= self.request_budget:
                logger.info("request_budget=%d reached, stopping batch yield", self.request_budget)
                curr_idx = targets.index(target)
                unprocessed_ids = [t.id for t in targets[curr_idx:]]
                CrawlTarget.objects.filter(id__in=unprocessed_ids).update(status=CrawlTarget.STATUS_PENDING)
                break

            self._requests_issued += 1

            if target.kind in (CrawlTarget.KIND_CALENDAR_HISTORY, CrawlTarget.KIND_PROFILE_HISTORY):
                yield self._build_sweep_history_request(target)
                continue

            yield scrapy.Request(
                url=target.url,
                callback=self.parse,
                errback=self.errback,
                meta={
                    "target_id": target.id,
                    "target_kind": target.kind,
                    "target_luma_id": target.luma_id,
                    "target_depth": target.depth,
                    "target_url": target.url,
                },
            )

    # ── Response routing ───────────────────────────────────────────────────

    def parse(self, response):
        self._touch_heartbeat()
        self._pages_fetched += 1
        log_saturation(self._pages_fetched, self._new_events, self._new_hosts)

        canonical_url = canonicalise(response.url)
        target_id = response.meta.get("target_id")
        depth = response.meta.get("target_depth", 0)

        if not response.meta.get("sweep_route"):
            self._mark_done(target_id, response.status, canonical_url)

        if target_id:
            from lumacrawl.models import CrawlTarget, UrlSubmission

            target = CrawlTarget.objects.filter(pk=target_id).first()
            if target and target.manual_submission_id:
                actual_kind = {
                    PAGE_KIND_EVENT: CrawlTarget.KIND_EVENT,
                    PAGE_KIND_CALENDAR: CrawlTarget.KIND_HOST_CALENDAR,
                    PAGE_KIND_HOST: CrawlTarget.KIND_HOST_PROFILE,
                    PAGE_KIND_CITY: CrawlTarget.KIND_CITY,
                    PAGE_KIND_CATEGORY: CrawlTarget.KIND_CATEGORY,
                }.get(classify_page(extract_next_data(response.text)))
                if actual_kind and actual_kind != target.kind:
                    UrlSubmission.objects.filter(pk=target.manual_submission_id).update(
                        status=UrlSubmission.STATUS_TYPE_MISMATCH,
                        error_message=f"Page content was {actual_kind}, not {target.kind}.",
                    )
                    CrawlTarget.objects.filter(pk=target.pk).update(status=CrawlTarget.STATUS_BLOCKED)
                    return

        # JSON API responses (from api.luma.com)
        content_type = response.headers.get("Content-Type", b"").decode()
        if "application/json" in content_type:
            try:
                api_data = json.loads(response.text)
                if response.meta.get("sweep_route"):
                    yield from self._handle_sweep_api(response, api_data)
                else:
                    yield from self._parse_paginated_api(response, api_data)
            except json.JSONDecodeError:
                logger.warning("Invalid JSON from %s", canonical_url)
            return

        # HTML pages — extract __NEXT_DATA__
        next_data = extract_next_data(response.text)
        page_kind = classify_page(next_data)

        # A personal calendar target redirects to its owner's profile page.
        # The target kind, not the final URL, decides that it is a calendar.
        target_kind = response.meta.get("target_kind")
        target_luma_id = response.meta.get("target_luma_id") or ""
        if (target_kind == "host_calendar" and page_kind == PAGE_KIND_HOST
                and str(target_luma_id).startswith("cal-")):
            yield from self._start_sweep(
                "calendar", target_luma_id, target_luma_id,
                response.meta.get("target_url") or canonical_url, depth,
            )
            return

        logger.info("parse: %s -> page_kind=%s depth=%d status=%d",
                    canonical_url, page_kind, depth, response.status)

        # Schema drift monitoring
        paths = observe_paths(next_data)
        observe_schema_paths(paths, page_kind)
        expected = EXPECTED_PATHS.get(page_kind, [])
        page_props = next_data.get("props", {}).get("pageProps", {})
        if page_kind == PAGE_KIND_CITY and isinstance(page_props.get("initialEvents"), list):
            expected = ["props.pageProps.place", "props.pageProps.initialEvents"]
        if expected:
            drifted = check_schema_drift(page_kind, expected)
            if drifted:
                raise_parser_health_failure(self, page_kind, drifted)
                return

        if page_kind == PAGE_KIND_DISCOVER:
            yield from self._handle_discover(next_data, canonical_url, depth)
        elif page_kind == PAGE_KIND_CITY:
            yield from self._handle_city(next_data, canonical_url, depth)
        elif page_kind == PAGE_KIND_CATEGORY:
            yield from self._handle_category(next_data, canonical_url, depth)
        elif page_kind == PAGE_KIND_EVENT:
            yield from self._handle_event(response, next_data, canonical_url, depth)
        elif page_kind == PAGE_KIND_HOST:
            yield from self._handle_host(next_data, canonical_url, depth)
        elif page_kind == PAGE_KIND_CALENDAR:
            yield from self._handle_calendar(next_data, canonical_url, depth)
        else:
            logger.debug("Unknown page kind at %s — skipping", canonical_url)

    def errback(self, failure):
        self._touch_heartbeat()
        from scrapy.spidermiddlewares.httperror import HttpError
        from lumacrawl.models import CrawlTarget

        request = failure.request
        target_id = request.meta.get("target_id")
        url = request.meta.get("target_url", request.url)
        logger.warning("Request failed: %s — %s", url, failure.getErrorMessage())

        if failure.check(HttpError):
            response = failure.value.response
            if response.status == 401:
                from lumacrawl.models import Host
                host_luma_id = request.meta.get("sweep_host_luma_id") or request.meta.get("sweep_api_id")
                if not host_luma_id and target_id:
                    t_obj = CrawlTarget.objects.filter(pk=target_id).first()
                    host_luma_id = t_obj.luma_id if t_obj else ""
                if host_luma_id:
                    Host.objects.filter(luma_id=host_luma_id).update(is_restricted=True)
                    CrawlTarget.objects.filter(luma_id=host_luma_id).update(
                        status=CrawlTarget.STATUS_RESTRICTED,
                        last_status_code=401,
                    )
                elif target_id:
                    CrawlTarget.objects.filter(pk=target_id).update(
                        status=CrawlTarget.STATUS_RESTRICTED,
                        last_status_code=401,
                    )
                logger.warning("Host/target %s returned HTTP 401; marked restricted and stopped retrying", host_luma_id or url)
                return
            if response.status == 400 and (request.meta.get("pagination_cursor") or request.meta.get("is_cursor_pagination")):
                if target_id:
                    target = CrawlTarget.objects.filter(pk=target_id).first()
                    if target and target.cursor_resets < 1:
                        logger.warning(
                            "Invalid or expired pagination cursor for %s; resetting cursor to restart from beginning",
                            url,
                        )
                        CrawlTarget.objects.filter(pk=target.pk).update(
                            cursor="",
                            cursor_resets=1,
                            status=CrawlTarget.STATUS_PENDING,
                            next_attempt_at=None,
                        )
                        route = request.meta.get("sweep_route")
                        api_id = request.meta.get("sweep_api_id")
                        period = request.meta.get("sweep_period", "past")
                        restart_url = host_sweep_api_url(route, api_id, period, cursor=None, limit=self.pagination_limit)
                        retry_meta = {k: v for k, v in request.meta.items() if not k.startswith("download_")}
                        retry_meta["cursor_resets"] = 1
                        retry_meta["pagination_cursor"] = ""
                        retry_meta["is_cursor_pagination"] = False
                        if hasattr(self, "crawler") and self.crawler and self.crawler.engine:
                            self.crawler.engine.crawl(
                                scrapy.Request(
                                    url=restart_url,
                                    callback=self.parse,
                                    errback=self.errback,
                                    meta=retry_meta,
                                    dont_filter=True,
                                )
                            )
                        return
                    else:
                        CrawlTarget.objects.filter(pk=target.pk).update(
                            status=CrawlTarget.STATUS_FAILED,
                            last_status_code=400,
                        )
                        self._sweep_failed(request)
                        return

        if request.meta.get("sweep_route"):
            self._sweep_failed(request)
            return
        self._schedule_retry(target_id, url)

    # ── Page handlers ──────────────────────────────────────────────────────

    def _handle_discover(self, next_data, url, depth):
        data = parse_discover(next_data)
        for event_stub in data.get("events", []):
            yield from self._enqueue_event_stub(event_stub, url, depth + 1)
        for city in data.get("cities", []):
            city_slug = str(city.get("slug") or "").casefold()
            country_allowed = _country_in_scope(city.get("country"), self._scope_countries)
            city_allowed = not self._scope_cities or city_slug in self._scope_cities
            if city_slug and country_allowed and city_allowed:
                yield FrontierItem(
                    url=f"https://luma.com/{city['slug']}",
                    kind="city", luma_id=city.get("api_id", ""),
                    country=city.get("country", ""),
                    priority=50, depth=depth + 1, discovered_from_url=url,
                )
                for cat in data.get("categories", []):
                    category_slug = str(cat.get("slug") or "").casefold()
                    category_allowed = not self._scope_categories or category_slug in self._scope_categories
                    if category_slug and category_allowed:
                        yield FrontierItem(
                            url=f"https://luma.com/discover/{city['slug']}/{cat['slug']}",
                            kind="category", luma_id=cat.get("api_id", ""),
                            country=city.get("country", ""),
                            priority=45, depth=depth + 1, discovered_from_url=url,
                        )

    def _handle_city(self, next_data, url, depth):
        data = parse_city_page(next_data)
        for event_stub in data.get("events", []):
            yield from self._enqueue_event_stub(event_stub, url, depth + 1)

    def _handle_category(self, next_data, url, depth):
        data = parse_discover(next_data)
        for event_stub in data.get("events", []):
            yield from self._enqueue_event_stub(event_stub, url, depth + 1)

        page_props = next_data.get("props", {}).get("pageProps", {})
        cat_page = page_props.get("categoryPage", {}) or {}
        cat = cat_page.get("category", {}) or page_props.get("category", {}) or {}
        cat_id = cat.get("api_id") or cat.get("id")
        if cat_id:
            place = page_props.get("place", {}) or {}
            api_url = paginated_events_api_url(category_id=cat_id, city_id=place.get("api_id"))
            yield scrapy.Request(
                url=api_url,
                callback=self.parse,
                meta={"source_url": url, "depth": depth + 1},
            )

    def _handle_event(self, response, next_data, url, depth):
        og = extract_open_graph(response.text)
        ld = extract_ld_json(response.text)
        description = extract_spark_description(response.text)
        data = parse_event(next_data, open_graph=og, ld_json=ld, spark_description=description)

        if not data.get("luma_id"):
            upcoming_event_id = response.meta.get("upcoming_event_id")
            if upcoming_event_id:
                from lumacrawl.models import Event
                if Event.objects.filter(pk=upcoming_event_id, is_removed=False).update(is_removed=True):
                    self._cancelled_events += 1
                logger.info("Upcoming event %s page has no event payload; marked is_removed=True", upcoming_event_id)
            else:
                logger.warning("Event at %s has no luma_id — skipping", url)
            return

        # Restrict stored events and host expansion according to crawler scope.
        if not self._is_event_in_scope(data):
            logger.debug("Skipping out-of-scope event at %s (country=%r)", url, data.get("country"))
            return
        page_props = next_data.get("props", {}).get("pageProps", {})
        city = page_props.get("place", {}) or page_props.get("city", {}) or {}
        city_slug = str(city.get("slug") or "").casefold()
        if self._scope_cities and city_slug and city_slug not in self._scope_cities:
            logger.debug("Skipping event outside selected city scope: %s", city_slug)
            return
        category_page = page_props.get("categoryPage", {}) or {}
        category = category_page.get("category", {}) or page_props.get("category", {}) or {}
        category_slug = str(category.get("slug") or "").casefold()
        if self._scope_categories and category_slug and category_slug not in self._scope_categories:
            logger.debug("Skipping event outside selected category scope: %s", category_slug)
            return

        from lumacrawl.models import Event
        existing_event = Event.objects.filter(luma_id=data.get("luma_id")).first()
        previous_hash = existing_event.content_hash if existing_event else None

        item = EventItem()
        for field in EventItem.fields:
            if field in data:
                item[field] = data[field]
        item["source_url"] = url
        if not item.get("discovered_via"):
            item["discovered_via"] = self._discovered_via_for_target(response.meta.get("target_id"))
        yield item
        if existing_event is None:
            if not self._pipeline_counting:
                self._new_events += 1
        elif _is_event_cancelled_payload(data.get("raw_json", {})):
            if not existing_event.is_removed:
                Event.objects.filter(pk=existing_event.pk).update(is_removed=True)
                self._cancelled_events += 1
        elif previous_hash != Event.compute_hash(data.get("raw_json", {})):
            if not self._pipeline_counting:
                self._changed_events += 1

        if response.meta.get("upcoming_mode"):
            return

        if depth < self.max_depth:
            country = normalize_country(data.get("country") or "")
            for host_ref in data.get("hosts", []):
                slug = host_ref.get("slug")
                host_identifier = slug or host_ref.get("luma_id")
                if host_identifier:
                    yield FrontierItem(
                        url=host_url(host_identifier), kind="host_profile",
                        luma_id=host_ref.get("luma_id", ""),
                        country=country or "IN",
                        priority=60, depth=depth + 1, discovered_from_url=url,
                    )
            calendar_id = data.get("calendar_luma_id")
            if calendar_id:
                calendar_slug = data.get("calendar_slug")
                yield FrontierItem(
                    url=calendar_url(calendar_slug) if calendar_slug else f"https://luma.com/calendar/{calendar_id}",
                    kind="host_calendar", luma_id=calendar_id,
                    country=country or "IN",
                    priority=55, depth=depth + 1, discovered_from_url=url,
                )

    def _handle_host(self, next_data, url, depth):
        data = parse_host(next_data)
        if not data.get("luma_id"):
            return

        from lumacrawl.models import Host
        if Host.objects.filter(luma_id=data["luma_id"], excluded=True).exists():
            logger.info("Skipping excluded host profile %s", data["luma_id"])
            return

        item = HostItem()
        for field in HostItem.fields:
            if field in data:
                item[field] = data[field]
        item["source_url"] = url
        yield item
        self._new_hosts += 1

        events_before = self._new_events
        if depth < self.max_depth:
            for event_stub in data.get("events", []):
                yield from self._enqueue_event_stub(event_stub, url, depth + 1)
        new_found = self._new_events - events_before

        if data.get("luma_id"):
            update_host_yield_score(data["luma_id"], new_found)
        set_recrawl_after(url, bool(data.get("events")))

        # Page both periods through the profile JSON route to exhaustion.
        yield from self._start_sweep(
            "profile", data["luma_id"], data["luma_id"], url, depth,
        )

    def _handle_calendar(self, next_data, url, depth):
        data = parse_calendar(next_data)
        if not data.get("luma_id"):
            return

        from lumacrawl.models import Host
        if Host.objects.filter(luma_id=data["luma_id"], excluded=True).exists():
            logger.info("Skipping excluded calendar %s", data["luma_id"])
            return

        item = HostItem()
        for field in HostItem.fields:
            if field in data:
                item[field] = data[field]
        item["source_url"] = url
        yield item

        if depth < self.max_depth:
            for event_stub in data.get("events", []):
                yield from self._enqueue_event_stub(event_stub, url, depth + 1)

        # Page both periods through the calendar JSON route to exhaustion.
        yield from self._start_sweep(
            "calendar", data["luma_id"], data["luma_id"], url, depth,
        )

    # ── Host sweeps ────────────────────────────────────────────────────────

    def _start_sweep(self, route, api_id, host_luma_id, source_url, depth):
        """Request the future and past lists for one host route."""
        if not api_id:
            return
        for period in ("future", "past"):
            meta = {
                "source_url": source_url,
                "depth": depth + 1,
                "sweep_route": route,
                "sweep_api_id": api_id,
                "sweep_host_luma_id": host_luma_id,
                "sweep_period": period,
                "sweep_page": 1,
                "is_backfilled": (period == "past"),
            }
            yield scrapy.Request(
                url=host_sweep_api_url(route, api_id, period, limit=self.pagination_limit),
                callback=self.parse,
                errback=self.errback,
                meta=meta,
                dont_filter=True,
            )

    def _handle_sweep_api(self, response, api_data):
        meta = response.meta
        route = meta["sweep_route"]
        api_id = meta["sweep_api_id"]
        period = meta.get("sweep_period", "future")
        depth = meta.get("depth", 1)
        source_url = meta.get("source_url", response.url)
        target_id = meta.get("target_id")
        is_backfilled = meta.get("is_backfilled", False) or (period == "past")

        result = parse_sweep_response(api_data, route, is_backfilled=is_backfilled)
        latency_ms = round(float(response.meta.get("download_latency", 0.0)) * 1000.0, 2)
        events_count = len(result.get("events", []))
        has_more = result.get("has_more", False)
        next_cursor = result.get("next_cursor")
        status_code = getattr(response, "status", 200)
        logger.info(
            "[SWEEP_REQ] url=%s status=%d latency_ms=%.2f events=%d has_more=%s next_cursor=%s",
            response.url, status_code, latency_ms, events_count, has_more, next_cursor or "None",
        )
        upcoming_mode = meta.get("upcoming_mode", False)
        for event in result["events"]:
            if not self._is_event_in_scope(event):
                continue
            item = EventItem()
            for field in EventItem.fields:
                if field in event:
                    item[field] = event[field]
            item["source_url"] = source_url
            if is_backfilled:
                item["is_backfilled"] = True
            if upcoming_mode:
                from lumacrawl.models import Event
                ev_id = event.get("luma_id")
                if ev_id:
                    self._upcoming_seen_ids.setdefault(api_id, set()).add(ev_id)
                existing_ev = Event.objects.filter(luma_id=ev_id).only("id", "content_hash", "is_removed").first() if ev_id else None
                if existing_ev is None:
                    if not self._pipeline_counting:
                        self._new_events += 1
                elif _is_event_cancelled_payload(event.get("raw_json", {})):
                    if not existing_ev.is_removed:
                        Event.objects.filter(pk=existing_ev.pk).update(is_removed=True)
                        self._cancelled_events += 1
                elif existing_ev.content_hash != Event.compute_hash(event.get("raw_json", {})):
                    if not self._pipeline_counting:
                        self._changed_events += 1
                yield item
                if existing_ev is None and event.get("is_partial") and event.get("url"):
                    if not self.request_budget or self._requests_issued < self.request_budget:
                        self._requests_issued += 1
                        ev_req_url = event["url"] if str(event["url"]).startswith(("http://", "https://")) else event_url(str(event["url"]).lstrip("/"))
                        yield scrapy.Request(
                            url=ev_req_url,
                            callback=self.parse,
                            errback=self._on_upcoming_error,
                            dont_filter=True,
                            meta={"upcoming_mode": True, "depth": depth + 1},
                        )
            else:
                if not self._pipeline_counting:
                    from lumacrawl.models import Event
                    ev_id = event.get("luma_id")
                    if ev_id and ev_id not in self._seen_new_event_ids and not Event.objects.filter(luma_id=ev_id).exists():
                        self._seen_new_event_ids.add(ev_id)
                        self._new_events += 1
                yield item
                yield from self._enqueue_swept_event_detail(event, source_url, depth)
                yield from self._enqueue_event_relations(event, source_url, depth, is_backfilled=is_backfilled)

        if upcoming_mode and not (result.get("has_more") and result.get("next_cursor")):
            # Verify any known future events (> 30m out) on this calendar that disappeared from period=upcoming
            from django.utils import timezone
            from lumacrawl.models import Event
            seen = self._upcoming_seen_ids.get(api_id, set())
            missing_qs = (
                Event.objects.filter(
                    calendar__luma_id=api_id,
                    start_at__gte=timezone.now() + timedelta(minutes=30),
                    start_at__lte=timezone.now() + timedelta(days=60),
                    is_out_of_scope=False,
                    is_removed=False,
                )
                .exclude(luma_id__in=seen)
                .exclude(url="")
                .only("id", "luma_id", "url")
            )
            for missing_ev in missing_qs:
                if self.request_budget and self._requests_issued >= self.request_budget:
                    break
                self._requests_issued += 1
                missing_url = missing_ev.url if missing_ev.url.startswith(("http://", "https://")) else event_url(missing_ev.url.lstrip("/"))
                yield scrapy.Request(
                    url=missing_url,
                    callback=self.parse,
                    errback=self._on_upcoming_error,
                    dont_filter=True,
                    meta={
                        "upcoming_event_id": missing_ev.pk,
                        "upcoming_event_luma_id": missing_ev.luma_id,
                        "upcoming_mode": True,
                        "depth": depth + 1,
                    },
                )

        if result.get("has_more") and result.get("next_cursor"):
            next_cursor = result["next_cursor"]
            if target_id:
                from lumacrawl.models import CrawlTarget
                CrawlTarget.objects.filter(pk=target_id).update(cursor=next_cursor)

            # Per-calendar cap of N pages per run
            current_page = max(self._pages_per_calendar.get(api_id, 0), int(meta.get("sweep_page", 1)))
            if route == "calendar":
                self._pages_per_calendar[api_id] = current_page
            if route == "calendar" and self.per_calendar_page_cap and current_page >= self.per_calendar_page_cap:
                logger.info(
                    "per_calendar_page_cap=%d reached for calendar %s (page %d), saving cursor and yielding to next target",
                    self.per_calendar_page_cap, api_id, current_page,
                )
                if target_id:
                    from lumacrawl.models import CrawlTarget
                    CrawlTarget.objects.filter(pk=target_id).update(status=CrawlTarget.STATUS_PENDING, cursor=next_cursor)
                return

            # Per-profile cap of N pages per run
            current_profile_page = max(self._pages_per_profile.get(api_id, 0), int(meta.get("sweep_page", 1)))
            if route in ("profile", "user"):
                self._pages_per_profile[api_id] = current_profile_page
            if route in ("profile", "user") and self.per_profile_page_cap and current_profile_page >= self.per_profile_page_cap:
                logger.info(
                    "per_profile_page_cap=%d reached for profile %s (page %d), saving cursor and yielding to next target",
                    self.per_profile_page_cap, api_id, current_profile_page,
                )
                if target_id:
                    from lumacrawl.models import CrawlTarget
                    CrawlTarget.objects.filter(pk=target_id).update(status=CrawlTarget.STATUS_PENDING, cursor=next_cursor)
                return

            if self.event_cap and self._new_events >= self.event_cap:
                logger.info("event_cap=%d reached during sweep, stopping next page pagination", self.event_cap)
                if target_id:
                    from lumacrawl.models import CrawlTarget
                    CrawlTarget.objects.filter(pk=target_id).update(status=CrawlTarget.STATUS_PENDING)
                return

            if self.max_pages and self._pages_fetched >= self.max_pages:
                logger.info("max_pages=%d reached during sweep, stopping next page pagination", self.max_pages)
                if target_id:
                    from lumacrawl.models import CrawlTarget
                    CrawlTarget.objects.filter(pk=target_id).update(status=CrawlTarget.STATUS_PENDING)
                return

            if self.request_budget and self._requests_issued >= self.request_budget:
                logger.info("request_budget=%d reached during sweep, stopping next page pagination", self.request_budget)
                if target_id:
                    from lumacrawl.models import CrawlTarget
                    CrawlTarget.objects.filter(pk=target_id).update(status=CrawlTarget.STATUS_PENDING)
                return

            state = self._read_run_control()
            if state in ("paused", "stopped"):
                logger.info("Crawl control is '%s', stopping sweep pagination and preserving cursor", state)
                if target_id:
                    from lumacrawl.models import CrawlTarget
                    CrawlTarget.objects.filter(pk=target_id).update(status=CrawlTarget.STATUS_PENDING, cursor=next_cursor)
                return

            if route == "calendar":
                self._pages_per_calendar[api_id] = current_page + 1
            if route in ("profile", "user"):
                self._pages_per_profile[api_id] = current_profile_page + 1
            next_page_num = (current_page + 1) if route == "calendar" else (current_profile_page + 1)
            next_meta = {k: v for k, v in meta.items() if not k.startswith("download_")}
            next_meta["sweep_page"] = next_page_num
            next_meta["pagination_cursor"] = next_cursor
            next_meta["is_cursor_pagination"] = True
            self._requests_issued += 1
            yield scrapy.Request(
                url=host_sweep_api_url(route, api_id, period, next_cursor, limit=self.pagination_limit),
                callback=self.parse,
                errback=self.errback,
                meta=next_meta,
                dont_filter=True,
            )
        else:
            if target_id:
                from lumacrawl.models import CrawlTarget
                CrawlTarget.objects.filter(pk=target_id).update(
                    status=CrawlTarget.STATUS_DONE,
                    cursor="",
                    next_attempt_at=None,
                )
            self._record_sweep_complete(route, meta.get("sweep_host_luma_id") or api_id, period)

    def _is_event_in_scope(self, event):
        """Check if an event is in scope according to self.scope ('IN' or 'ALL').

        Rules:
        - ALL: save every event regardless of country.
        - IN:
          - Save events whose country normalizes to 'IN'.
          - Drop events with explicit non-empty country != 'IN'.
          - Online events (no country or location_type == 'online'):
            Saved ONLY if host or calendar is already in the DB as India-based.
        """
        if self.scope == "ALL":
            return True

        from crawler.urls import normalize_country
        country = normalize_country(event.get("country") or "")
        if country == "IN":
            return True
        if country:
            return False

        # Online or unspecified country:
        tz = (event.get("timezone") or "").strip().lower()
        if tz in ("asia/kolkata", "asia/calcutta"):
            return True

        if self.online_event_rule == "strict":
            return False

        # host_based fallback:
        from lumacrawl.models import Host
        cal_id = event.get("calendar_luma_id")
        if cal_id:
            cal = Host.objects.filter(luma_id=cal_id).first()
            if cal and cal.is_india_based():
                return True

        for host_ref in event.get("hosts", []):
            h_id = host_ref.get("luma_id") if isinstance(host_ref, dict) else getattr(host_ref, "luma_id", None)
            if h_id:
                h = Host.objects.filter(luma_id=h_id).first()
                if h and h.is_india_based():
                    return True

        return False

    def _event_matches_snowball_filter(self, event):
        """Check if an event satisfies the snowball country/region filter."""
        if self.scope == "ALL":
            return True

        # In IN mode, follow snowball relations only from events that are in scope
        if not self._is_event_in_scope(event):
            return False

        if not self.snowball_countries and not self.snowball_regions:
            return True

        event_country = (event.get("country") or "").strip()
        event_region = (event.get("region") or "").strip()
        event_city = (event.get("city") or "").strip()

        if self.snowball_countries:
            if event_country:
                if not _country_in_scope(event_country, self.snowball_countries):
                    return False
            else:
                loc_text = f"{event_region} {event_city}".strip().casefold()
                alias_matches = any(
                    _country_in_scope(token, self.snowball_countries)
                    for token in loc_text.split()
                ) if loc_text else False
                if not alias_matches:
                    return False

        if self.snowball_regions:
            loc_str = f"{event_region} {event_city}".strip().casefold()
            if not any(r in loc_str for r in self.snowball_regions):
                return False

        return True

    def _enqueue_swept_event_detail(self, event, source_url, depth):
        from lumacrawl.models import Event

        url = event.get("url") or ""
        luma_id = event.get("luma_id") or ""
        if not url or not luma_id:
            return
        existing = Event.objects.filter(luma_id=luma_id).values_list("is_partial", flat=True).first()
        if existing is False:
            return
        yield FrontierItem(
            url=url, kind="event", luma_id=event["luma_id"],
            country=event.get("country", ""),
            priority=70, depth=depth, discovered_from_url=source_url,
            requeue=True,
        )

    def _enqueue_event_relations(self, event, source_url, depth, is_backfilled=False):
        from lumacrawl.models import Host, CrawlTarget

        if depth >= self.max_depth:
            logger.info(
                "incomplete: depth limit hit for target %s (depth=%d >= max_depth=%d); stopping snowball branch",
                source_url, depth, self.max_depth,
            )
            return

        if not self._event_matches_snowball_filter(event):
            logger.info(
                "Skipping snowball relations for event %s outside snowball filter (country=%s, region=%s)",
                event.get("luma_id"), event.get("country"), event.get("region"),
            )
            return

        country = event.get("country", "")
        seen_hosts = set()
        for host_ref in event.get("hosts", []):
            host_luma_id = host_ref.get("luma_id")
            slug = host_ref.get("slug")
            if not host_luma_id or host_luma_id in seen_hosts:
                continue
            seen_hosts.add(host_luma_id)

            if Host.objects.filter(luma_id=host_luma_id, excluded=True).exists():
                logger.info("Dropping relation enqueue for tombstoned host %s", host_luma_id)
                continue

            url = host_url(slug) if slug else f"https://luma.com/user/{host_luma_id}"
            yield FrontierItem(
                url=url, kind="host_profile", luma_id=host_luma_id,
                country=country, priority=60, depth=depth + 1,
                discovered_from_url=source_url,
            )
            if is_backfilled:
                host_obj = Host.objects.filter(luma_id=host_luma_id).first()
                if not self._is_host_complete_for_scope(host_obj):
                    history_url = host_sweep_api_url("profile", host_luma_id, "past", limit=self.pagination_limit)
                    yield FrontierItem(
                        url=history_url, kind=CrawlTarget.KIND_PROFILE_HISTORY,
                        luma_id=host_luma_id, country=country,
                        priority=-10, depth=depth + 1,
                        discovered_from_url=source_url,
                    )

        calendar = event.get("calendar") or {}
        calendar_id = event.get("calendar_luma_id") or calendar.get("api_id")
        if calendar_id:
            if Host.objects.filter(luma_id=calendar_id, excluded=True).exists():
                logger.info("Dropping calendar relation enqueue for tombstoned host %s", calendar_id)
            else:
                slug = calendar.get("slug")
                url = calendar_url(slug) if slug else f"https://luma.com/calendar/{calendar_id}"
                yield FrontierItem(
                    url=url, kind="host_calendar", luma_id=calendar_id,
                    country=country, priority=55, depth=depth + 1,
                    discovered_from_url=source_url,
                )
                if is_backfilled:
                    cal_obj = Host.objects.filter(luma_id=calendar_id).first()
                    if not self._is_host_complete_for_scope(cal_obj):
                        cal_history_url = host_sweep_api_url("calendar", calendar_id, "past", limit=self.pagination_limit)
                        yield FrontierItem(
                            url=cal_history_url, kind=CrawlTarget.KIND_CALENDAR_HISTORY,
                            luma_id=calendar_id, country=country,
                            priority=-10, depth=depth + 1,
                            discovered_from_url=source_url,
                        )

    def _is_host_complete_for_scope(self, host_obj):
        """Return True if host's past events sweep is complete for current scope and online rule.

        Rules:
        - If host not marked complete: False
        - If past_events_scope is None/empty (legacy sweep): False (re-swept once)
        - If past_events_scope == 'ALL': complete for both ALL and IN -> True
        - If past_events_scope == 'IN':
          - If self.scope != 'IN': False
          - Check online rule:
            - host_rule = getattr(host_obj, "past_events_online_rule", None)
            - If not host_rule: False (legacy or unrecorded rule, triggers re-sweep)
            - If host_rule != self.online_event_rule: False (rule changed, triggers re-sweep)
            - return True
        """
        if not host_obj or not getattr(host_obj, "past_events_complete", False):
            return False
        host_scope = getattr(host_obj, "past_events_scope", None)
        if not host_scope:
            return False
        if host_scope == "ALL":
            return True
        if host_scope == "IN":
            if self.scope != "IN":
                return False
            host_rule = getattr(host_obj, "past_events_online_rule", None)
            if host_rule and host_rule != self.online_event_rule:
                return False
            return True
        return False

    def _record_sweep_complete(self, route, host_luma_id, period):
        """Mark a route's past list complete and recompute the host flag."""
        if period != "past" or not host_luma_id:
            return
        from django.utils import timezone
        from lumacrawl.models import Host

        host = Host.objects.filter(luma_id=host_luma_id).first()
        if not host:
            host, _ = Host.objects.get_or_create(
                luma_id=host_luma_id,
                defaults={"kind": Host.KIND_CALENDAR if route == "calendar" else Host.KIND_USER},
            )
        field = "profile_swept_at" if route in ("profile", "user") else "calendar_swept_at"
        setattr(host, field, timezone.now())
        current_scope_str = self.scope
        update_fields = [field]
        if hasattr(host, "past_events_scope"):
            host.past_events_scope = current_scope_str
            update_fields.append("past_events_scope")
        if hasattr(host, "past_events_online_rule"):
            host.past_events_online_rule = self.online_event_rule
            update_fields.append("past_events_online_rule")
        host.save(update_fields=update_fields)
        self._recompute_past_complete(host)

        if route == "calendar":
            # A personal calendar's completion also satisfies its owner's
            # calendar route.
            owners = Host.objects.filter(personal_calendar=host)
            for owner in owners:
                owner.calendar_swept_at = host.calendar_swept_at
                owner_fields = ["calendar_swept_at"]
                if hasattr(owner, "past_events_scope"):
                    owner.past_events_scope = host.past_events_scope
                    owner_fields.append("past_events_scope")
                if hasattr(owner, "past_events_online_rule"):
                    owner.past_events_online_rule = host.past_events_online_rule
                    owner_fields.append("past_events_online_rule")
                owner.save(update_fields=owner_fields)
                self._recompute_past_complete(owner)

    @staticmethod
    def _recompute_past_complete(host):
        """A host is complete only when every required route finished."""
        required = []
        if host.kind == host.KIND_USER:
            required.append("profile_swept_at")
        if host.kind == host.KIND_CALENDAR or host.personal_calendar_id:
            required.append("calendar_swept_at")
        complete = bool(required) and all(getattr(host, field) for field in required)
        if host.past_events_complete != complete:
            host.past_events_complete = complete
            host.save(update_fields=["past_events_complete"])

    def _sweep_failed(self, request):
        """Clear a route's completion and queue a retry before any re-crawl."""
        from django.utils import timezone
        from lumacrawl.models import CrawlTarget, Host

        route = request.meta.get("sweep_route")
        host_luma_id = request.meta.get("sweep_host_luma_id")
        period = request.meta.get("sweep_period")
        logger.warning(
            "Host sweep request failed: route=%s host=%s period=%s",
            route, host_luma_id, period,
        )
        if period != "past" or not host_luma_id:
            return

        host = Host.objects.filter(luma_id=host_luma_id).first()
        if host:
            field = "profile_swept_at" if route in ("profile", "user") else "calendar_swept_at"
            setattr(host, field, None)
            host.past_events_complete = False
            host.save(update_fields=[field, "past_events_complete"])
            if route == "calendar":
                for owner in Host.objects.filter(personal_calendar=host):
                    owner.calendar_swept_at = None
                    owner.past_events_complete = False
                    owner.save(update_fields=["calendar_swept_at", "past_events_complete"])

        source_url = canonicalise(request.meta.get("source_url") or "")
        if source_url:
            CrawlTarget.objects.filter(url=source_url).update(
                status=CrawlTarget.STATUS_PENDING,
                next_attempt_at=timezone.now(),
                priority=90,
                attempts=0,
            )

    def _discovered_via_for_target(self, target_id):
        """Infer an event's first route from the target that discovered it."""
        from lumacrawl.models import CrawlTarget, Event

        if not target_id:
            return ""
        target = (
            CrawlTarget.objects.select_related("discovered_from")
            .filter(pk=target_id)
            .first()
        )
        if not target:
            return ""
        if target.manual_submission_id or target.source == CrawlTarget.SOURCE_MANUAL:
            return Event.VIA_MANUAL
        parent = target.discovered_from
        if parent is None:
            return Event.VIA_DISCOVER
        if parent.kind == CrawlTarget.KIND_HOST_CALENDAR:
            return Event.VIA_CALENDAR
        if parent.kind == CrawlTarget.KIND_HOST_PROFILE:
            return Event.VIA_PROFILE
        return Event.VIA_DISCOVER


    def _parse_paginated_api(self, response, api_data):
        source_url = response.meta.get("source_url", "")
        depth = response.meta.get("depth", 1)
        result = parse_paginated_events_api(api_data)
        for event_stub in result.get("events", []):
            yield from self._enqueue_event_stub(event_stub, source_url, depth)
        if result.get("has_more") and result.get("next_cursor"):
            next_url = paginated_events_api_url(cursor=result["next_cursor"])
            yield scrapy.Request(
                url=next_url, callback=self.parse,
                meta={"source_url": source_url, "depth": depth},
            )

    # ── Helpers ────────────────────────────────────────────────────────────

    def _enqueue_event_stub(self, event_stub, source_url, depth):
        if not _is_india(event_stub.get("country")):
            return
        slug = event_stub.get("slug")
        raw_url = str(event_stub.get("url") or "").strip()
        if raw_url.startswith(("https://", "http://")):
            url = raw_url
        elif raw_url.startswith("/"):
            url = f"https://luma.com{raw_url}"
        elif raw_url.startswith("https:"):
            url = f"https://luma.com/{raw_url[len('https:'):].lstrip('/')}"
        else:
            event_slug = raw_url or slug
            url = f"https://luma.com/{event_slug}" if event_slug else None
        if url:
            yield FrontierItem(
                url=url, kind="event",
                luma_id=event_stub.get("luma_id", ""),
                    country=event_stub.get("country", ""),
                priority=70, depth=depth, discovered_from_url=source_url,
            )

    def _mark_done(self, target_id, status_code, url):
        from django.utils import timezone
        from lumacrawl.models import CrawlTarget, Event
        if target_id:
            CrawlTarget.objects.filter(id=target_id).update(
                status=CrawlTarget.STATUS_DONE,
                last_status_code=status_code,
                last_crawled_at=timezone.now(),
            )
        if status_code == 404:
            Event.objects.filter(url=url).update(is_removed=True)

    def _mark_failed(self, target_id):
        from lumacrawl.models import CrawlTarget
        if target_id:
            CrawlTarget.objects.filter(id=target_id).update(status=CrawlTarget.STATUS_FAILED)

    def _schedule_retry(self, target_id, url):
        from django.utils import timezone
        from lumacrawl.models import CrawlTarget
        if target_id:
            target = CrawlTarget.objects.filter(id=target_id).first()
            if target:
                if target.attempts >= 3:
                    CrawlTarget.objects.filter(id=target_id).update(status=CrawlTarget.STATUS_FAILED)
                else:
                    backoff = min(60 * (2 ** target.attempts), 3600)
                    CrawlTarget.objects.filter(id=target_id).update(
                        status=CrawlTarget.STATUS_PENDING,
                        attempts=target.attempts + 1,
                        next_attempt_at=timezone.now() + timedelta(seconds=backoff),
                    )

    def _finish_crawl_run(self):
        if not self.crawl_run_id:
            return
        from lumacrawl.run_control import update_run_stats
        try:
            update_run_stats(
                self.crawl_run_id, pages_fetched=self._pages_fetched,
                events_new=self._new_events, events_changed=self._changed_events,
                events_cancelled=self._cancelled_events, hosts_discovered=self._new_hosts,
                items_truncated=self._truncated_items, items_dropped=self._dropped_items,
            )
        except Exception as exc:
            logger.error("Could not finish CrawlRun: %s", exc)


def _is_event_cancelled_payload(raw_json: dict) -> bool:
    """Return True if an event payload indicates the event was cancelled or deleted."""
    if not isinstance(raw_json, dict):
        return False
    ev = raw_json.get("event") if isinstance(raw_json.get("event"), dict) else raw_json
    if not isinstance(ev, dict):
        return False
    if str(ev.get("visibility") or "").lower() == "cancelled":
        return True
    if str(ev.get("event_status") or ev.get("status") or "").lower() in ("cancelled", "canceled", "deleted"):
        return True
    if ev.get("is_cancelled") or ev.get("cancelled_at") or ev.get("deleted_at"):
        return True
    return False


def _is_india(country):
    return str(country or "").strip().casefold() in {"in", "india", "भारत", "bharat"}


def _country_in_scope(country, countries):
    aliases = {
        "in": {"in", "india", "bharat", "भारत"},
        "india": {"in", "india", "bharat", "भारत"},
        "bharat": {"in", "india", "bharat", "भारत"},
        "भारत": {"in", "india", "bharat", "भारत"},
    }
    value = str(country or "").strip().casefold()
    allowed = {str(item).strip().casefold() for item in countries or []}
    if not allowed:
        return True
    for item in allowed:
        if value in aliases.get(item, {item}):
            return True
    return False

