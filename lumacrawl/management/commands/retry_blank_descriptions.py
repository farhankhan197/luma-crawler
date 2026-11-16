"""Polite, bounded event-page retries for blank India descriptions."""

import json
import re
from pathlib import Path

import scrapy
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from scrapy.crawler import CrawlerProcess
from scrapy.utils.project import get_project_settings

from crawler.parsers.event import parse_event
from crawler.parsers.next_data import extract_next_data, extract_spark_description
from crawler.urls import canonicalise, classify_page, PAGE_KIND_EVENT
from lumacrawl.models import Event


class _DescriptionRetrySpider(scrapy.Spider):
    name = "luma_blank_description_retry"

    def __init__(self, targets=None, **kwargs):
        super().__init__(**kwargs)
        self.targets = targets or []
        self.results = []
        self.blocked_status = None

    async def start(self):
        for target in self.targets:
            yield scrapy.Request(
                target["url"],
                callback=self.parse,
                errback=self.errback,
                meta={"event_id": target["event_id"], "handle_httpstatus_all": True},
                dont_filter=True,
            )

    def parse(self, response):
        if response.status in (403, 429):
            self.blocked_status = response.status
            self.crawler.engine.close_spider(self, reason=f"blocked_http_{response.status}")
            return

        result = {
            "event_id": response.meta["event_id"],
            "url": response.url,
            "status_code": response.status,
            "description": "",
            "description_status": "blank",
            "error": "",
        }
        if response.status != 200:
            result["error"] = f"HTTP {response.status}"
            self.results.append(result)
            return

        next_data = extract_next_data(response.text)
        if classify_page(next_data) != PAGE_KIND_EVENT:
            result["error"] = "Page did not contain a recognized Luma event payload"
            self.results.append(result)
            return

        parsed = parse_event(
            next_data,
            spark_description=extract_spark_description(response.text),
        )
        if parsed.get("luma_id") != result["event_id"]:
            result["error"] = "Fetched event ID did not match the blank database event"
            self.results.append(result)
            return

        result["description"] = parsed.get("description", "")
        result["description_status"] = "present" if result["description"].strip() else "confirmed_empty"
        self.results.append(result)

    def errback(self, failure):
        response = getattr(failure.value, "response", None)
        status = getattr(response, "status", None)
        if status in (403, 429):
            self.blocked_status = status
            self.crawler.engine.close_spider(self, reason=f"blocked_http_{status}")
            return
        self.results.append({
            "event_id": failure.request.meta.get("event_id", ""),
            "url": failure.request.url,
            "status_code": status or "",
            "description": "",
            "description_status": "blank",
            "error": "Request failed",
        })


class Command(BaseCommand):
    help = "Re-fetch at most seven blank India event descriptions; default mode never writes the DB."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=7, help="Maximum event pages (1–7).")
        parser.add_argument("--delay", type=float, default=1.5, help="Minimum delay between requests.")
        parser.add_argument("--dry-run", action="store_true", help="List targets without fetching.")
        parser.add_argument("--apply", action="store_true", help="Save verified responses to the database.")
        parser.add_argument("--output", default="", help="Optional JSONL path for fetched results.")

    def handle(self, *args, **options):
        limit = options["limit"]
        delay = options["delay"]
        if limit < 1 or limit > 7:
            raise CommandError("--limit must be between 1 and 7 for this approved live check.")
        if delay < 1.1:
            raise CommandError("--delay must be at least 1.1 seconds.")

        events = list(
            Event.objects.filter(
                country__in=["IN", "India"],
                is_removed=False,
                description_status=Event.DESCRIPTION_BLANK,
                description="",
            ).order_by("id")[:limit]
        )
        targets = [
            {"event_id": event.luma_id, "event_pk": event.pk, "url": canonicalise(event.url or event.slug)}
            for event in events
        ]
        targets = [target for target in targets if target["url"]]
        if options["dry_run"]:
            for target in targets:
                self.stdout.write(f"Would fetch {target['event_id']}: {target['url']}")
            self.stdout.write(f"Dry run: {len(targets)} targets; no network or database writes.")
            return
        if not targets:
            self.stdout.write("No blank India descriptions to retry.")
            return

        contact = getattr(settings, "CRAWLER_CONTACT_EMAIL", "").strip()
        if not contact or contact == "admin@example.com" or not re.fullmatch(r"[^\s@]+@[^\s@]+", contact):
            raise CommandError("Set CRAWLER_CONTACT_EMAIL to a truthful contact address before fetching.")

        results, blocked_status = self._crawl_urls(targets, delay, contact)
        if blocked_status in (403, 429):
            raise CommandError(
                f"Luma returned HTTP {blocked_status}; stopped immediately. No results were saved."
            )
        if options["output"]:
            self._write_results(options["output"], results)

        errors = [result for result in results if result.get("error")]
        if options["apply"]:
            if errors or len(results) != len(targets):
                raise CommandError("Not all requested event pages were verified; no database updates applied.")
            self._apply_results(targets, results)

        fetched = len(results)
        verified = sum(not result.get("error") for result in results)
        self.stdout.write(
            f"Fetched {fetched} event pages; {verified} verified; {len(errors)} errors. "
            f"Database writes: {'applied' if options['apply'] else 'none (use --apply after review)'}."
        )

    def _crawl_urls(self, targets, delay, contact):
        crawler_settings = get_project_settings()
        crawler_settings.set("ITEM_PIPELINES", {}, priority="cmdline")
        crawler_settings.set("DOWNLOADER_MIDDLEWARES", {
            "crawler.middlewares.BlockDetectorMiddleware": None,
            "crawler.middlewares.ProxyMiddleware": None,
            "scrapy.downloadermiddlewares.httpproxy.HttpProxyMiddleware": None,
        }, priority="cmdline")
        crawler_settings.set("ROBOTSTXT_OBEY", True, priority="cmdline")
        crawler_settings.set("AUTOTHROTTLE_ENABLED", True, priority="cmdline")
        crawler_settings.set("AUTOTHROTTLE_START_DELAY", delay, priority="cmdline")
        crawler_settings.set("AUTOTHROTTLE_TARGET_CONCURRENCY", 1.0, priority="cmdline")
        crawler_settings.set("CONCURRENT_REQUESTS", 1, priority="cmdline")
        crawler_settings.set("CONCURRENT_REQUESTS_PER_DOMAIN", 1, priority="cmdline")
        crawler_settings.set("DOWNLOAD_DELAY", delay, priority="cmdline")
        crawler_settings.set("USER_AGENT", f"LumaResearchCrawler/1.0 (+mailto:{contact})", priority="cmdline")
        process = CrawlerProcess(crawler_settings)
        crawler = process.create_crawler(_DescriptionRetrySpider)
        process.crawl(crawler, targets=targets)
        process.start(stop_after_crawl=True)
        spider = crawler.spider
        return spider.results, spider.blocked_status

    @staticmethod
    def _write_results(output_path, results):
        path = Path(output_path)
        if not path.is_absolute():
            path = Path.cwd() / path
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as output:
            for result in results:
                output.write(json.dumps(result, ensure_ascii=False) + "\n")

    @staticmethod
    @transaction.atomic
    def _apply_results(targets, results):
        result_by_id = {result["event_id"]: result for result in results}
        event_by_id = {
            event.luma_id: event
            for event in Event.objects.select_for_update().filter(
                pk__in=[target["event_pk"] for target in targets]
            )
        }
        if len(event_by_id) != len(targets):
            raise CommandError("A selected event disappeared before retry results could be applied.")
        if any(
            event.description_status != Event.DESCRIPTION_BLANK or event.description
            for event in event_by_id.values()
        ):
            raise CommandError("A selected event changed during the fetch; no results were applied.")
        for event_id, event in event_by_id.items():
            result = result_by_id[event_id]
            event.description = result["description"]
            event.description_status = result["description_status"]
            event.last_seen_at = timezone.now()
            event.save(update_fields=["description", "description_status", "last_seen_at"])
