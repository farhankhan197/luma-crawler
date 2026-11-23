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
            "--dry-run", action="store_true",
            help="Dry run reporting only (default behavior when --apply is omitted).",
        )
        parser.add_argument(
            "--limit", type=int, default=0,
            help="Limit to first N incomplete hosts.",
        )
        parser.add_argument(
            "--never-enqueued", action="store_true",
            help="Filter strictly to hosts that have no history targets currently in CrawlTarget.",
        )
        parser.add_argument(
            "--only-calendars", action="store_true",
            help="Enqueue only calendar history targets (omit user profile history targets).",
        )

    def handle(self, *args, **options):
        apply = options["apply"]
        limit = options["limit"]
        never_enqueued = options["never_enqueued"]

        hosts = Host.objects.filter(excluded=False, past_events_complete=False).order_by("pk")
        if never_enqueued:
            enqueued_luma_ids = set(
                CrawlTarget.objects.filter(
                    kind__in=[CrawlTarget.KIND_CALENDAR_HISTORY, CrawlTarget.KIND_PROFILE_HISTORY]
                ).values_list("luma_id", flat=True)
            )
            hosts = hosts.exclude(luma_id__in=enqueued_luma_ids)

        if limit:
            hosts = hosts[:limit]
        hosts = list(hosts)

        cal_hosts = sum(1 for h in hosts if h.kind == Host.KIND_CALENDAR)
        user_hosts = len(hosts) - cal_hosts
        self.stdout.write(
            f"Found {len(hosts)} hosts with past_events_complete=False "
            f"({'never-enqueued' if never_enqueued else 'total'}) "
            f"(Calendars: {cal_hosts:,}, Users: {user_hosts:,})."
        )

        planned = []
        cal_targets = 0
        prof_targets = 0
        only_calendars = options.get("only_calendars", False)
        for host in hosts:
            if host.kind == Host.KIND_CALENDAR:
                url = host_sweep_api_url("calendar", host.luma_id, "past")
                planned.append((url, CrawlTarget.KIND_CALENDAR_HISTORY, host.luma_id))
                cal_targets += 1
            else:
                if not only_calendars:
                    url = host_sweep_api_url("profile", host.luma_id, "past")
                    planned.append((url, CrawlTarget.KIND_PROFILE_HISTORY, host.luma_id))
                    prof_targets += 1
                if host.personal_calendar and not host.personal_calendar.past_events_complete:
                    cal_url = host_sweep_api_url("calendar", host.personal_calendar.luma_id, "past")
                    planned.append((cal_url, CrawlTarget.KIND_CALENDAR_HISTORY, host.personal_calendar.luma_id))
                    cal_targets += 1

        self.stdout.write(f"Total planned backfill targets: {len(planned):,} (Calendar: {cal_targets:,}, Profile: {prof_targets:,})")

        # Request estimation based on observed averages:
        # - Calendars average ~1.8 requests with 20-page cap
        # - User profiles average ~1.05 requests
        est_cal_reqs = round(cal_targets * 1.8)
        est_prof_reqs = round(prof_targets * 1.05)
        est_total_reqs = est_cal_reqs + est_prof_reqs
        self.stdout.write(
            f"Estimated request budget: ~{est_total_reqs:,} requests "
            f"(~{est_cal_reqs:,} calendar requests + ~{est_prof_reqs:,} profile requests)."
        )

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
