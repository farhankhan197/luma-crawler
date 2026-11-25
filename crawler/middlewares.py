"""
crawler/middlewares.py
----------------------
Downloader middlewares:
  1. BlockDetectorMiddleware  — detects 403/429/challenge and pauses the crawl
  2. ProxyMiddleware          — weighted-random proxy selection with cooldown/scoring
"""
from __future__ import annotations
import collections
import logging
import random
import statistics
import time
from datetime import timedelta

from scrapy import signals
from scrapy.exceptions import IgnoreRequest

logger = logging.getLogger(__name__)

# Challenge page indicators (content-based detection on non-JSON/HTML responses)
_CHALLENGE_PATTERNS = [
    b"enable javascript",
    b"checking your browser",
    b"just a moment",
    b"cloudflare",
    b"ddos-guard",
    b"access denied",
    b"bot detection",
    b"captcha",
    b"turnstile",
]

# Exponential backoff base delay (seconds) for block events
_BLOCK_BACKOFF_BASE = 30
LATENCY_TAIL_WINDOW = 20
LATENCY_P90_THRESHOLD = 10.0  # seconds
LATENCY_EXTREME_THRESHOLD = 30.0  # seconds
LATENCY_EXTREME_COUNT = 3


class BlockDetectorMiddleware:
    """
    Detects block signals (403, 429, challenge pages) and tail latency pauses.

    Ground rule: on repeated blocks, back off exponentially then pause.
    Ground rule: tail latency pause if p90 of last 20 requests > 10.0s or 3 requests > 30.0s.
    Does NOT rotate proxies to bypass blocks.
    """

    def __init__(self, crawler):
        self.crawler = crawler
        self._consecutive_blocks = 0
        self._last_backoff = _BLOCK_BACKOFF_BASE
        self._recent_latencies: collections.deque[float] = collections.deque(maxlen=LATENCY_TAIL_WINDOW)

    @classmethod
    def from_crawler(cls, crawler):
        mw = cls(crawler)
        crawler.signals.connect(mw.spider_opened, signal=signals.spider_opened)
        return mw

    def spider_opened(self, spider):
        logger.info("BlockDetectorMiddleware active for %s", spider.name)

    def process_response(self, request, response, spider):
        # Tail latency stop rule: pause if p90 of last 20 requests > 10s or 3 requests > 30s
        latency = None
        try:
            latency = response.meta.get("download_latency")
        except AttributeError:
            if isinstance(getattr(request, "meta", None), dict):
                latency = request.meta.get("download_latency")
        if not isinstance(latency, (int, float)) and isinstance(getattr(request, "meta", None), dict):
            latency = request.meta.get("download_latency")
        if latency is not None:
            try:
                self._recent_latencies.append(float(latency))
            except (ValueError, TypeError):
                pass

            extreme_count = sum(1 for lat in self._recent_latencies if lat > LATENCY_EXTREME_THRESHOLD)
            p90_exceeded = False
            p90_val = 0.0
            if len(self._recent_latencies) >= LATENCY_TAIL_WINDOW:
                sorted_lats = sorted(self._recent_latencies)
                p90_val = sorted_lats[int(len(sorted_lats) * 0.90)]
                p90_exceeded = p90_val > LATENCY_P90_THRESHOLD

            trip_reason = None
            if p90_exceeded:
                trip_reason = f"p90 latency of last {len(self._recent_latencies)} requests is {p90_val:.2f}s (exceeds {LATENCY_P90_THRESHOLD:.1f}s threshold)"
            elif extreme_count >= LATENCY_EXTREME_COUNT:
                trip_reason = f"{extreme_count} requests in the last {len(self._recent_latencies)} exceeded {LATENCY_EXTREME_THRESHOLD:.1f}s"

            if trip_reason:
                reason = f"Tail latency stop rule: {trip_reason}"
                self._recent_latencies.clear()
                logger.critical(
                    "CRAWL PAUSED: %s. Persisting pause state.",
                    reason,
                )
                from lumacrawl.run_control import pause_for_block
                pause_for_block(run_id=getattr(spider, "crawl_run_id", None), reason=reason)
                raise IgnoreRequest(f"Crawl paused due to tail latency: {reason}")

        if response.status in (403, 429):
            return self._handle_block(request, response, spider, reason=f"HTTP {response.status}")

        if response.status == 400 and request.meta.get("cursor_resets", 0) >= 1:
            return self._handle_block(request, response, spider, reason="repeated HTTP 400 cursor rejection")

        # Challenge page detection (content-based on non-JSON/HTML responses)
        content_type = response.headers.get(b"Content-Type", b"").decode("latin1", errors="ignore").lower()
        is_json = "application/json" in content_type

        if not is_json:
            body_lower = response.body[:4096].lower()
            if any(pat in body_lower for pat in _CHALLENGE_PATTERNS):
                return self._handle_block(request, response, spider, reason="challenge page detected")
        else:
            # For JSON responses, verify it does not contain explicit challenge error objects
            try:
                import json
                payload = json.loads(response.body)
                if isinstance(payload, dict) and payload.get("error") in ("challenge_required", "captcha_required", "blocked"):
                    return self._handle_block(request, response, spider, reason="JSON challenge error")
            except Exception:
                # Malformed JSON or HTML disguised with JSON content type
                body_lower = response.body[:4096].lower()
                if any(pat in body_lower for pat in _CHALLENGE_PATTERNS):
                    return self._handle_block(request, response, spider, reason="challenge page detected")

        # Success — reset block counter
        self._consecutive_blocks = 0
        self._last_backoff = _BLOCK_BACKOFF_BASE
        return response

    def process_exception(self, request, exception, spider):
        return None  # Let retry middleware handle network errors

    def _handle_block(self, request, response, spider, reason: str):
        self._consecutive_blocks += 1
        backoff = min(self._last_backoff * (2 ** (self._consecutive_blocks - 1)), 600)
        self._last_backoff = backoff

        logger.warning(
            "BLOCK SIGNAL: %s on %s (consecutive=%d). "
            "Backing off %.0fs then pausing crawl.",
            reason, request.url, self._consecutive_blocks, backoff,
        )

        # Mark this target as blocked in the DB
        try:
            from lumacrawl.models import CrawlTarget
            from crawler.urls import canonicalise
            CrawlTarget.objects.filter(url=canonicalise(request.url)).update(
                status=CrawlTarget.STATUS_BLOCKED,
                last_status_code=response.status,
            )
        except Exception as exc:
            logger.error("Failed to update CrawlTarget on block: %s", exc)

        try:
            from lumacrawl.run_control import increment_block_count
            increment_block_count(getattr(spider, "crawl_run_id", None))
        except Exception as exc:
            logger.error("Failed to update CrawlRun block count: %s", exc)

        # After threshold (3 consecutive), pause the whole crawl
        if self._consecutive_blocks >= 3:
            logger.error(
                "CRAWL PAUSED: %d consecutive blocks. Reason: %s. "
                "Resume manually after investigating.",
                self._consecutive_blocks, reason,
            )
            from lumacrawl.run_control import pause_for_block

            pause_for_block(run_id=getattr(spider, "crawl_run_id", None), reason=reason)
            # IgnoreRequest prevents retry middleware from switching proxies.
            raise IgnoreRequest(f"Crawl paused due to block: {reason}")

        time.sleep(backoff)
        raise IgnoreRequest(f"Request blocked: {reason}")


class GlobalRateLimitMiddleware:
    """Apply the shared server-side ceiling to direct and proxied requests."""

    def process_request(self, request, spider):
        from crawler.throttle import wait_for_request_slot

        is_backfill = bool(request.meta.get("is_backfilled"))
        wait_for_request_slot(is_backfill=is_backfill)

    def process_response(self, request, response, spider):
        proxy_pk = request.meta.get("_proxy_pk")
        if proxy_pk:
            ProxyMiddleware(True)._on_success(proxy_pk)
        return response

    def process_exception(self, request, exception, spider):
        proxy_pk = request.meta.get("_proxy_pk")
        if proxy_pk:
            ProxyMiddleware(True)._on_failure(proxy_pk)
        return None


class ProxyMiddleware:
    """
    Weighted-random proxy selection from the Proxy model.

    Rules (from spec):
    - Only active proxies (elite/anonymous, http/https) are used
    - Selection is weighted by score
    - Failed proxies go into cooldown; 5 consecutive failures -> active=False
    - If all proxies are in cooldown, fall back to direct connection
    - Block signals from Luma are NOT handled here — that is BlockDetectorMiddleware's job
    - Rate limits are GLOBAL — adding proxies does NOT raise req/s
    """

    EMA_ALPHA = 0.2  # EMA smoothing factor for proxy scores
    COOLDOWN_SECONDS = 300  # 5 minute cooldown after failure
    MAX_CONSECUTIVE_FAILURES = 5

    def __init__(self, use_proxies: bool):
        self.use_proxies = use_proxies

    @classmethod
    def from_crawler(cls, crawler):
        from django.conf import settings
        from django.core.cache import cache
        use = cache.get("crawler:use_proxies", getattr(settings, "USE_PROXIES", False))
        mw = cls(use_proxies=use)
        return mw

    def process_request(self, request, spider):
        if not self.use_proxies:
            return None  # Direct connection

        proxy = self._pick_proxy()
        if proxy is None:
            logger.debug("ProxyMiddleware: all proxies in cooldown — using direct connection")
            return None

        request.meta["proxy"] = proxy.url
        request.meta["_proxy_pk"] = proxy.pk
        logger.debug("ProxyMiddleware: using proxy %s for %s", proxy, request.url)
        return None


    @staticmethod
    def _pick_proxy():
        from django.utils import timezone
        from lumacrawl.models import Proxy

        now = timezone.now()
        from django.db import models
        available = list(
            Proxy.objects.filter(
                active=True,
                protocol__in=["http", "https"],
                anonymity__in=["elite", "anonymous"],
            ).filter(
                models.Q(cooldown_until__isnull=True) | models.Q(cooldown_until__lte=now)
            )
        )
        if not available:
            return None

        # Weighted random by score (scores are >= 0)
        total = sum(max(p.score, 0.001) for p in available)
        r = random.uniform(0, total)
        cumulative = 0
        for proxy in available:
            cumulative += max(proxy.score, 0.001)
            if r <= cumulative:
                # Update last_used_at
                Proxy.objects.filter(pk=proxy.pk).update(last_used_at=now)
                return proxy
        return available[-1]

    def _on_success(self, proxy_pk: int):
        from lumacrawl.models import Proxy
        try:
            proxy = Proxy.objects.get(pk=proxy_pk)
            proxy.success_count += 1
            proxy.consecutive_failures = 0
            proxy.score = (1 - self.EMA_ALPHA) * proxy.score + self.EMA_ALPHA * 1.0
            proxy.save(update_fields=["success_count", "consecutive_failures", "score"])
        except Exception as exc:
            logger.debug("ProxyMiddleware._on_success error: %s", exc)

    def _on_failure(self, proxy_pk: int):
        from django.utils import timezone
        from lumacrawl.models import Proxy
        try:
            proxy = Proxy.objects.get(pk=proxy_pk)
            proxy.fail_count += 1
            proxy.consecutive_failures += 1
            proxy.score = (1 - self.EMA_ALPHA) * proxy.score + self.EMA_ALPHA * 0.0
            if proxy.consecutive_failures >= self.MAX_CONSECUTIVE_FAILURES:
                proxy.active = False
                logger.warning("ProxyMiddleware: proxy %s deactivated after %d failures", proxy, proxy.consecutive_failures)
            else:
                proxy.cooldown_until = timezone.now() + timedelta(seconds=self.COOLDOWN_SECONDS)
            proxy.save(update_fields=["fail_count", "consecutive_failures", "score", "active", "cooldown_until"])
        except Exception as exc:
            logger.debug("ProxyMiddleware._on_failure error: %s", exc)


# Fix missing import
