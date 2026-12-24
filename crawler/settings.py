"""
crawler/settings.py
-------------------
Scrapy project settings.  Boots Django first so pipelines can use the ORM.
"""
import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.conf import settings as dj_settings  # noqa: E402

# ── Identity ─────────────────────────────────────────────────────────────────
# Force classic Twisted reactor so Django ORM can be called synchronously
# in spider callbacks and signals without SynchronousOnlyOperation errors.
# Note: On Linux/Docker deployments, AsyncioSelectorReactor is recommended for Scrapy 2.20+.
# SelectReactor is kept here for Windows compatibility with the existing event loop.
TWISTED_REACTOR = "twisted.internet.selectreactor.SelectReactor"
REMOTE_CONTROL_ENABLED = False

BOT_NAME = "luma_crawler"
SPIDER_MODULES = ["crawler.spiders"]
NEWSPIDER_MODULE = "crawler.spiders"

contact = getattr(dj_settings, "CRAWLER_CONTACT_EMAIL", "admin@example.com")
USER_AGENT = f"LumaResearchCrawler/1.0 (+mailto:{contact})"

# ── Politeness (CRITICAL — treat as requirements) ────────────────────────────
ROBOTSTXT_OBEY = True
AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = float(getattr(dj_settings, "CRAWL_START_DELAY", 1.5))
AUTOTHROTTLE_MAX_DELAY = 60.0
AUTOTHROTTLE_TARGET_CONCURRENCY = 2.0
CONCURRENT_REQUESTS = int(getattr(dj_settings, "CRAWL_MAX_CONCURRENCY", 4))
CONCURRENT_REQUESTS_PER_DOMAIN = 2
DOWNLOAD_DELAY = float(getattr(dj_settings, "CRAWL_START_DELAY", 1.5))

# ── Retry ─────────────────────────────────────────────────────────────────────
RETRY_ENABLED = True
RETRY_TIMES = 3
RETRY_HTTP_CODES = [500, 502, 503, 504, 408]

# ── HTTP Cache (dev only) ─────────────────────────────────────────────────────
HTTPCACHE_ENABLED = False  # Enable locally for development to avoid re-fetching

# ── Middlewares ───────────────────────────────────────────────────────────────
DOWNLOADER_MIDDLEWARES = {
    # Block detector FIRST — must intercept 403/429 before retry fires
    "crawler.middlewares.BlockDetectorMiddleware": 90,
    "crawler.middlewares.GlobalRateLimitMiddleware": 100,
    # Proxy injection before Scrapy's own proxy middleware
    "crawler.middlewares.ProxyMiddleware": 350,
    "scrapy.downloadermiddlewares.httpproxy.HttpProxyMiddleware": 400,
    "scrapy.downloadermiddlewares.retry.RetryMiddleware": 550,
}

SPIDER_MIDDLEWARES = {
    "scrapy.spidermiddlewares.depth.DepthMiddleware": 900,
}

# ── Pipelines ─────────────────────────────────────────────────────────────────
ITEM_PIPELINES = {
    "crawler.pipelines.HostPipeline": 200,
    "crawler.pipelines.EventPipeline": 300,
    "crawler.pipelines.FrontierPipeline": 400,
}

# ── Logging ───────────────────────────────────────────────────────────────────
LOG_LEVEL = "INFO"
LOG_FORMAT = "%(asctime)s [%(name)s] %(levelname)s: %(message)s"

# ── Request headers ───────────────────────────────────────────────────────────
DEFAULT_REQUEST_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en",
}

# ── Telnet console (disable in prod) ─────────────────────────────────────────
TELNETCONSOLE_ENABLED = False

# ── Stats ─────────────────────────────────────────────────────────────────────
STATS_CLASS = "scrapy.statscollectors.MemoryStatsCollector"

