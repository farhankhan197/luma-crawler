"""
management command: seed_frontier
Fetches luma.com/discover, reads cities + categories, inserts CrawlTarget rows.
Optionally reads extra seed URLs from a file.
"""
import logging
import time

import requests
from django.core.management.base import BaseCommand, CommandError

from crawler.parsers.next_data import extract_next_data
from crawler.parsers.discover import parse_discover
from crawler.urls import canonicalise, discover_url
from lumacrawl.models import CrawlTarget

logger = logging.getLogger(__name__)

LUMA_BASE = "https://luma.com"


class Command(BaseCommand):
    help = "Seed the crawl frontier with Luma discover cities and categories."

    def add_arguments(self, parser):
        parser.add_argument(
            "--seeds",
            type=str,
            help="Path to a text file with extra seed URLs (one per line).",
        )

    def handle(self, *args, **options):
        from django.conf import settings
        contact = getattr(settings, "CRAWLER_CONTACT_EMAIL", "admin@example.com")
        headers = {"User-Agent": f"LumaResearchCrawler/1.0 (+mailto:{contact})"}

        self.stdout.write("Fetching luma.com/discover ...")
        time.sleep(1.5)
        try:
            resp = requests.get(discover_url(), headers=headers, timeout=30)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise CommandError(f"Failed to fetch discover page: {exc}") from exc

        next_data = extract_next_data(resp.text)
        if not next_data:
            raise CommandError("Could not extract __NEXT_DATA__ from discover page.")

        data = parse_discover(next_data)
        created = 0

        # Discover page itself
        targets = [
            CrawlTarget(
                url=canonicalise(discover_url()),
                kind=CrawlTarget.KIND_SEED,
                priority=100, depth=0,
            )
        ]

        for city in data.get("cities", []):
            slug = city.get("slug")
            if slug and str(city.get("country") or "").strip().casefold() == "in":
                targets.append(CrawlTarget(
                    url=canonicalise(f"{LUMA_BASE}/{slug}"),
                    kind=CrawlTarget.KIND_CITY,
                    luma_id=city.get("api_id", ""),
                    country=city.get("country", ""),
                    priority=50, depth=1,
                ))

        for city in data.get("cities", []):
            if str(city.get("country") or "").strip().casefold() != "in":
                continue
            for cat in data.get("categories", []):
                if cat.get("slug") and city.get("slug"):
                    targets.append(CrawlTarget(
                        url=canonicalise(f"{LUMA_BASE}/discover/{city['slug']}/{cat['slug']}"),
                        kind=CrawlTarget.KIND_CATEGORY,
                        luma_id=cat.get("api_id", ""),
                        country="IN",
                        priority=45, depth=1,
                    ))

        for event_stub in data.get("events", []):
            if str(event_stub.get("country") or "").strip().casefold() not in {"in", "india", "भारत", "bharat"}:
                continue
            slug = event_stub.get("slug")
            if slug:
                targets.append(CrawlTarget(
                    url=canonicalise(f"{LUMA_BASE}/{slug}"),
                    kind=CrawlTarget.KIND_EVENT,
                    luma_id=event_stub.get("luma_id", ""),
                    country=event_stub.get("country", ""),
                    priority=70, depth=1,
                ))

        # Optional extra seeds from file
        seeds_file = options.get("seeds")
        if seeds_file:
            try:
                with open(seeds_file) as f:
                    for line in f:
                        url = line.strip()
                        if url and url.startswith("http"):
                            targets.append(CrawlTarget(
                                url=canonicalise(url),
                                kind=CrawlTarget.KIND_SEED,
                                priority=80, depth=0,
                            ))
            except OSError as exc:
                self.stderr.write(f"Warning: could not read seeds file: {exc}")

        # Refresh country on existing event targets seeded before country-aware
        # filtering, while preserving their status and crawl metadata.
        for target in targets:
            if target.kind == CrawlTarget.KIND_EVENT and target.country:
                CrawlTarget.objects.filter(url=target.url).update(country=target.country)

        for target in targets:
            target.source = CrawlTarget.SOURCE_SEED

        created_objs = CrawlTarget.objects.bulk_create(targets, ignore_conflicts=True)
        created = len(created_objs)

        self.stdout.write(self.style.SUCCESS(
            f"Seeded frontier: {len(data.get('cities',[]))} cities, "
            f"{len(data.get('categories',[]))} categories, "
            f"{len(data.get('events',[]))} events. "
            f"{created} new CrawlTarget rows."
        ))
