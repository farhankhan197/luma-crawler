"""lumacrawl/management/commands/enqueue_backfill.py

Seed historical backfill crawl targets for hosts whose history is incomplete (REQ-007A-01).
Dry run by default; ``--apply`` creates missing CrawlTarget records.
"""
from django.core.management.base import BaseCommand

from crawler.urls import host_sweep_api_url
from lumacrawl.models import CrawlTarget, Host


class Command(BaseCommand):
    help = "Seed historical backfill targets for hosts where past_events_complete=False."

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply", action="store_true",
            help="Create the backfill targets in CrawlTarget. Without this flag, only reports.",
        )
        parser.add_argument(
            "--limit", type=int, default=0,
            help="Limit to first N incomplete hosts.",
        )

    def handle(self, *args, **options):
        apply = options["apply"]
        limit = options["limit"]

        hosts = Host.objects.filter(excluded=False, past_events_complete=False).order_by("pk")
        if limit:
            hosts = hosts[:limit]
        hosts = list(hosts)

        self.stdout.write(f"Found {len(hosts)} hosts with past_events_complete=False.")

        planned = []
        for host in hosts:
            if host.kind == Host.KIND_CALENDAR:
                url = host_sweep_api_url("calendar", host.luma_id, "past")
                planned.append((url, CrawlTarget.KIND_CALENDAR_HISTORY, host.luma_id))
            else:
                url = host_sweep_api_url("profile", host.luma_id, "past")
                planned.append((url, CrawlTarget.KIND_PROFILE_HISTORY, host.luma_id))
                if host.personal_calendar and not host.personal_calendar.past_events_complete:
                    cal_url = host_sweep_api_url("calendar", host.personal_calendar.luma_id, "past")
                    planned.append((cal_url, CrawlTarget.KIND_CALENDAR_HISTORY, host.personal_calendar.luma_id))

        self.stdout.write(f"Total planned backfill targets: {len(planned)}")

        if not apply:
            self.stdout.write(self.style.WARNING("Dry run only. Use --apply to create targets."))
            return

        created_count = 0
        existing_count = 0
        for url, kind, luma_id in planned:
            _target, created = CrawlTarget.objects.get_or_create(
                url=url,
                defaults={
                    "kind": kind,
                    "source": CrawlTarget.SOURCE_DISCOVERED,
                    "luma_id": luma_id,
                    "status": CrawlTarget.STATUS_PENDING,
                    "priority": -10,
                    "depth": 0,
                    "cursor": "",
                    "cursor_resets": 0,
                },
            )
            if created:
                created_count += 1
            else:
                existing_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully enqueued backfill targets: {created_count} created, {existing_count} already existed."
            )
        )
