"""
crawler/learning.py
-------------------
Self-learning behaviours for the Luma crawler.
Each function is small, separately testable, with thresholds in settings.

Behaviours:
  1. Host yield scoring (EMA of new events per crawl)
  2. Adaptive re-crawl interval
  3. Seed expansion (auto-enqueue new city/category slugs)
  4. Schema drift watch (pause on unexpected path disappearance)
  5. Throttle/proxy tuning is handled by AutoThrottle + ProxyMiddleware
"""
from __future__ import annotations
import logging
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.db import models

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 1. Host yield scoring
# ---------------------------------------------------------------------------
def update_host_yield_score(host_luma_id: str, new_events_found: int) -> None:
    """
    Update the EMA yield score for a host after a crawl.

    score_new = alpha * new_events_found + (1 - alpha) * score_old

    High-yield hosts will have CrawlTarget.priority raised accordingly.
    """
    from lumacrawl.models import Host, CrawlTarget
    from crawler.urls import canonicalise

    alpha = float(getattr(settings, "HOST_YIELD_DECAY", 0.9))
    # Treat 0.9 as the EMA alpha (higher = faster adaptation)
    # Invert: score goes DOWN if no events found, UP if many found
    normalised_yield = min(new_events_found / 10.0, 1.0)  # cap at 1.0

    try:
        host = Host.objects.get(luma_id=host_luma_id)
        new_score = alpha * host.yield_score + (1 - alpha) * normalised_yield
        host.yield_score = new_score
        host.save(update_fields=["yield_score"])

        # Update frontier priority for this host's URL
        host_url = f"https://luma.com/user/{host.slug}" if host.slug else None
        if host_url:
            priority = int(new_score * 100)
            CrawlTarget.objects.filter(url=canonicalise(host_url)).update(priority=priority)

        logger.debug(
            "Yield score for host %s: %.3f (new_events=%d)",
            host_luma_id, new_score, new_events_found,
        )
    except Host.DoesNotExist:
        logger.debug("update_host_yield_score: host %s not found", host_luma_id)
    except Exception as exc:
        logger.warning("update_host_yield_score error: %s", exc)


# ---------------------------------------------------------------------------
# 2. Adaptive re-crawl interval
# ---------------------------------------------------------------------------
def compute_recrawl_interval(
    changed: bool,
    current_interval_hours: float,
) -> float:
    """
    Return the new re-crawl interval in hours.

    - After a change:   interval halves
    - After no change:  interval doubles
    - Floor:  RECRAWL_MIN_HOURS (default 6 hours)
    - Cap:    RECRAWL_MAX_DAYS * 24 hours (default 30 days = 720 hours)
    """
    floor_h = float(getattr(settings, "RECRAWL_MIN_HOURS", 6))
    cap_h = float(getattr(settings, "RECRAWL_MAX_DAYS", 30)) * 24

    if changed:
        new_interval = current_interval_hours / 2
    else:
        new_interval = current_interval_hours * 2

    return max(floor_h, min(cap_h, new_interval))


def set_recrawl_after(target_url: str, changed: bool) -> None:
    """
    Update CrawlTarget.recrawl_after based on whether the page changed.
    """
    from lumacrawl.models import CrawlTarget
    from crawler.urls import canonicalise

    url = canonicalise(target_url)
    try:
        target = CrawlTarget.objects.get(url=url)
        # Estimate current interval from recrawl_after
        if target.recrawl_after and target.last_crawled_at:
            current_h = (target.recrawl_after - target.last_crawled_at).total_seconds() / 3600
        else:
            current_h = float(getattr(settings, "RECRAWL_FUTURE_HOURS", 24))

        new_h = compute_recrawl_interval(changed, current_h)
        target.recrawl_after = timezone.now() + timedelta(hours=new_h)
        target.save(update_fields=["recrawl_after"])
    except CrawlTarget.DoesNotExist:
        pass
    except Exception as exc:
        logger.warning("set_recrawl_after error: %s", exc)


# ---------------------------------------------------------------------------
# 3. Seed expansion
# ---------------------------------------------------------------------------
def expand_seeds_from_payload(payload: dict, source_url: str) -> int:
    """
    Look for new city or category slugs inside any payload dict.
    Auto-insert them as CrawlTarget seeds.
    Returns count of new targets inserted.
    """
    from lumacrawl.models import CrawlTarget
    from crawler.urls import canonicalise, LUMA_BASE

    inserted = 0
    cities = payload.get("cities", [])
    categories = payload.get("categories", [])

    new_targets = []
    for city in cities:
        slug = city.get("slug") if isinstance(city, dict) else city
        if slug:
            url = canonicalise(f"{LUMA_BASE}/{slug}")
            new_targets.append(CrawlTarget(
                url=url, kind=CrawlTarget.KIND_CITY,
                priority=50, depth=0,
            ))

    for cat in categories:
        slug = cat.get("slug") if isinstance(cat, dict) else cat
        if slug:
            url = canonicalise(f"{LUMA_BASE}/{slug}")
            new_targets.append(CrawlTarget(
                url=url, kind=CrawlTarget.KIND_CATEGORY,
                priority=40, depth=0,
            ))

    if new_targets:
        created = CrawlTarget.objects.bulk_create(new_targets, ignore_conflicts=True)
        inserted = len(created)
        if inserted:
            logger.info("Seed expansion: %d new targets from %s", inserted, source_url)

    return inserted


# ---------------------------------------------------------------------------
# 4. Schema drift watch
# ---------------------------------------------------------------------------
def observe_schema_paths(paths: list[str], page_kind: str) -> None:
    """
    Record all field paths seen in a payload. Upsert SchemaObservation rows.
    """
    from lumacrawl.models import SchemaObservation

    for path in set(paths):
        try:
            SchemaObservation.objects.update_or_create(
                path=path, page_kind=page_kind,
                defaults={},  # auto_now handles last_seen_at
            )
            # Increment count without race condition
            SchemaObservation.objects.filter(path=path, page_kind=page_kind).update(
                count=models.F("count") + 1
            )
        except Exception as exc:
            logger.debug("observe_schema_paths error for %s: %s", path, exc)


def check_schema_drift(page_kind: str, expected_paths: list[str], window: int = 100) -> list[str]:
    """
    Check whether expected paths have disappeared from recent pages.

    Strategy: compare each expected path's count against the most-seen path
    for that page kind. If a path is seen in fewer than (1 - threshold) of
    pages relative to the most common path, it is considered drifted.

    Returns a list of drifted path strings. Empty list = no drift.
    """
    from lumacrawl.models import SchemaObservation

    threshold = float(getattr(settings, "SCHEMA_DRIFT_THRESHOLD", 0.20))
    drifted = []

    # Get total unique pages seen for this kind (approximated by the most-counted path)
    max_obs = (
        SchemaObservation.objects.filter(page_kind=page_kind)
        .aggregate(max_count=models.Max("count"))["max_count"] or 0
    )

    if max_obs < 10:
        # Not enough data to make a drift determination
        return []

    for path in expected_paths:
        obs = SchemaObservation.objects.filter(path=path, page_kind=page_kind).first()
        if obs is None:
            # Never seen — may be an optional/new field, skip
            continue
        # If this path appears in less than (1 - threshold) fraction of pages vs max, flag it
        path_ratio = obs.count / max_obs
        if path_ratio < (1 - threshold):
            drifted.append(path)

    if drifted:
        logger.error(
            "SCHEMA DRIFT detected for %s page kind. Missing paths: %s",
            page_kind, drifted,
        )

    return drifted


def raise_parser_health_failure(spider, page_kind: str, drifted_paths: list[str]) -> None:
    """Pause the spider and log a parser-health failure."""
    logger.error(
        "PARSER HEALTH FAILURE: pausing crawl. "
        "Page kind '%s' has drifted paths: %s",
        page_kind, drifted_paths,
    )
    try:
        spider.crawler.engine.pause()
    except Exception as exc:
        logger.error("Could not pause crawler engine: %s", exc)


# ---------------------------------------------------------------------------
# Saturation metric
# ---------------------------------------------------------------------------
def log_saturation(pages_fetched: int, new_events: int, new_hosts: int) -> None:
    """
    Log new hosts and events per 100 pages fetched.
    When both approach zero, the reachable graph is exhausted.
    """
    if pages_fetched > 0 and pages_fetched % 100 == 0:
        rate_events = new_events / (pages_fetched / 100)
        rate_hosts = new_hosts / (pages_fetched / 100)
        logger.info(
            "SATURATION | pages=%d new_events/100p=%.1f new_hosts/100p=%.1f",
            pages_fetched, rate_events, rate_hosts,
        )
        if rate_events < 1 and rate_hosts < 1:
            logger.info(
                "SATURATION: graph appears exhausted from current seeds. "
                "Events not linked to any seed or reachable host are invisible by design."
            )



