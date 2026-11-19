"""lumacrawl/management/commands/backfill_report.py

Reporting command for historical backfill coverage and incomplete depth branches (REQ-007A-07, AC-007A-11).
"""
import json

from django.core.management.base import BaseCommand
from django.db import models

from lumacrawl.models import CrawlTarget, Host


class Command(BaseCommand):
    help = "Generate backfill coverage and depth-truncation reports."

    def add_arguments(self, parser):
        parser.add_argument(
            "--incomplete-depth",
            action="store_true",
            help="List all hosts/calendars left incomplete due to depth truncation.",
        )
        parser.add_argument(
            "--depth-threshold",
            type=int,
            default=5,
            help="Depth limit threshold (default: 5).",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            help="Emit report output in JSON format.",
        )

    def handle(self, *args, **options):
        incomplete_depth = options["incomplete_depth"]
        depth_threshold = options["depth_threshold"]
        emit_json = options["json"]

        if not incomplete_depth:
            # Summary report
            total_hosts = Host.objects.count()
            complete_hosts = Host.objects.filter(past_events_complete=True).count()
            incomplete_hosts = Host.objects.filter(past_events_complete=False).count()
            self.stdout.write(f"Backfill Overview: Total Hosts={total_hosts}, Complete={complete_hosts}, Incomplete={incomplete_hosts}")
            return

        # Query targets at or beyond depth threshold whose hosts remain incomplete
        truncated_targets = CrawlTarget.objects.filter(
            depth__gte=depth_threshold,
        ).filter(
            models.Q(luma_id__isnull=False) & ~models.Q(luma_id="")
        ).order_by("-depth", "luma_id")

        results = []
        seen_hosts = set()

        for target in truncated_targets:
            host_id = target.luma_id
            if host_id in seen_hosts:
                continue
            seen_hosts.add(host_id)

            host = Host.objects.filter(luma_id=host_id).first()
            if host and host.past_events_complete:
                continue  # Host finished completely through another route

            events_count = host.event_hosts.count() if host else 0
            kind = host.kind if host else target.kind
            slug = host.slug if host else ""

            results.append({
                "slug": slug or "—",
                "kind": kind,
                "api_id": host_id,
                "reached_depth": target.depth,
                "events_found": events_count,
                "truncation_reason": f"Depth limit hit (depth={target.depth} >= max_depth={depth_threshold}); child snowball suppressed",
            })

        if emit_json:
            self.stdout.write(json.dumps(results, indent=2))
            return

        self.stdout.write(f"\n=== Incomplete Depth Truncation Report (Threshold: >= {depth_threshold}) ===")
        self.stdout.write(f"Total Hosts Left Incomplete by Depth: {len(results)}\n")

        if not results:
            self.stdout.write(self.style.SUCCESS("No hosts currently truncated by depth limit."))
            return

        header = f"{'Host Slug':<25} {'Kind':<10} {'API ID':<25} {'Depth':<6} {'Events':<8} {'Reason'}"
        self.stdout.write(header)
        self.stdout.write("-" * len(header))

        for r in results:
            self.stdout.write(
                f"{r['slug']:<25} {r['kind']:<10} {r['api_id']:<25} {r['reached_depth']:<6} {r['events_found']:<8} {r['truncation_reason']}"
            )
