"""Export non-excluded hosts associated with Indian events to CSV."""

import csv
import json
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db.models import Count, Q

from lumacrawl.models import Host


class Command(BaseCommand):
    help = "Export host profiles linked to Indian events; excluded hosts are omitted."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            default="",
            help="CSV path (default: exports/india_event_hosts_YYYY-MM-DD.csv).",
        )

    def handle(self, *args, **options):
        output_path = options["output"] or str(
            Path("exports") / f"india_event_hosts_{date.today().isoformat()}.csv"
        )
        path = Path(output_path)
        if not path.is_absolute():
            path = Path.cwd() / path
        path.parent.mkdir(parents=True, exist_ok=True)

        india_events = Q(event_hosts__event__country__in=["IN", "India"])
        hosts = (
            Host.objects.filter(india_events, event_hosts__event__is_removed=False, excluded=False)
            .annotate(india_event_count=Count(
                "event_hosts__event",
                filter=india_events & Q(event_hosts__event__is_removed=False),
                distinct=True,
            ))
            .distinct()
            .order_by("name", "luma_id")
        )
        columns = [
            "luma_id", "kind", "name", "bio", "website", "social_links", "luma_url",
            "timezone", "is_verified", "joined_at", "event_hosted_count",
            "event_attended_count", "india_event_count", "last_crawled_at",
        ]
        with path.open("w", encoding="utf-8-sig", newline="") as output:
            writer = csv.DictWriter(output, fieldnames=columns)
            writer.writeheader()
            count = 0
            for host in hosts.iterator():
                if host.kind == Host.KIND_CALENDAR:
                    host_url = f"https://luma.com/{host.slug}" if host.slug else ""
                else:
                    host_url = f"https://luma.com/user/{host.slug}" if host.slug else ""
                writer.writerow({
                    "luma_id": host.luma_id,
                    "kind": host.kind,
                    "name": host.name,
                    "bio": host.bio,
                    "website": host.website,
                    "social_links": json.dumps(host.social_links or {}, ensure_ascii=False, sort_keys=True),
                    "luma_url": host_url,
                    "timezone": host.timezone,
                    "is_verified": host.is_verified,
                    "joined_at": host.joined_at,
                    "event_hosted_count": host.event_hosted_count,
                    "event_attended_count": host.event_attended_count,
                    "india_event_count": host.india_event_count,
                    "last_crawled_at": host.last_crawled_at,
                })
                count += 1

        self.stdout.write(self.style.SUCCESS(f"Exported {count} hosts to {path}"))
