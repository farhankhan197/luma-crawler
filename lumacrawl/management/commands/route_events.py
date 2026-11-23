"""Route future events to pages and create draft posts (Spec 005).

``--dry-run`` prints every decision and reason and writes nothing. A real run
records a RoutingDecision for each event/page pair and one Draft Post per routed
page. No publishing and no network request is made; images are drawn locally.
"""
from datetime import datetime, timezone as dt_timezone

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import InstagramPage
from lumacrawl.models import (
    BlocklistKeyword, Event, RoutingConfig,
)
from lumacrawl.routing_service import create_draft, record_decisions, route_events_batch


def _pages():
    return list(
        InstagramPage.objects.filter(page_categories__isnull=False)
        .distinct()
        .prefetch_related("page_categories__category")
        .order_by("name", "pk")
    )


class Command(BaseCommand):
    help = "Route future events to pages and create draft posts (dry run by default is opt-in)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Print decisions; write nothing.")
        parser.add_argument("--limit", type=int, default=0, help="Only consider the first N events.")
        parser.add_argument("--event", type=str, default="", help="Only this event luma_id.")
        parser.add_argument("--no-images", action="store_true", help="Write drafts without rendering images.")

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        now = timezone.now()
        config = RoutingConfig.objects.first() if dry_run else RoutingConfig.load()
        if config is None:
            config = RoutingConfig()

        events = Event.objects.filter(start_at__gt=now, is_removed=False, is_out_of_scope=False).order_by("start_at", "pk")
        if options["event"]:
            events = events.filter(luma_id=options["event"])
        if options["limit"]:
            events = events[: options["limit"]]
        events = list(events)
        pages = _pages()
        blocklist = list(BlocklistKeyword.objects.values_list("keyword", flat=True))
        run_id = "routing-" + datetime.now(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")

        counts = {"routed": 0, "review": 0, "skipped": 0, "drafts": 0, "errors": 0}
        if dry_run:
            self.stdout.write(self.style.WARNING(
                f"Dry run: {len(events)} event(s), {len(pages)} page(s); nothing will be written."
            ))

        for event, candidates in route_events_batch(events, pages, config, now, blocklist):
            if not candidates:
                continue
            for item in candidates:
                counts[item["outcome"]] += 1
                self.stdout.write(
                    f"[{item['outcome']}] score={item['score']:>3} "
                    f"{event.luma_id} -> {item['page'].name}: {item['reason']}"
                )
            if dry_run:
                continue
            with transaction.atomic():
                routed = record_decisions(event, candidates, run_id)
                for item in routed:
                    created = self._create_draft(
                        event, item, config, images=not options["no_images"]
                    )
                    if created < 0:
                        counts["errors"] += 1
                    else:
                        counts["drafts"] += created

        summary = (
            f"Run {run_id}: {len(events)} events, {len(pages)} pages. "
            f"routed={counts['routed']} review={counts['review']} skipped={counts['skipped']} "
            f"drafts={counts['drafts']} errors={counts['errors']}."
        )
        self.stdout.write(self.style.WARNING(summary) if dry_run else self.style.SUCCESS(summary))

    def _create_draft(self, event, item, config, images=True):
        try:
            post = create_draft(event, item["page"], item.get("category"), images=images)
        except Exception as exc:  # keep the draft visible with a plain error
            self.stderr.write(
                f"Draft render failed for {event.luma_id} -> {item['page'].name}: {exc}"
            )
            return -1
        if post is None:
            self.stderr.write(
                f"No draft for {event.luma_id} -> {item['page'].name} "
                "(already exists or no active caption template)."
            )
            return 0
        return 1
