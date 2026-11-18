"""Management command: trim_past_event_json (Spec 007 / REQ-007-09)."""

from django.core.management.base import BaseCommand
from lumacrawl.retention import trim_past_event_json


class Command(BaseCommand):
    help = "Trim raw_json payloads on past events older than retention period (default 180 days)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=None,
            help="Retention period in days (defaults to EVENT_RAW_JSON_RETENTION_DAYS or 180).",
        )

    def handle(self, *args, **options):
        days = options.get("days")
        trimmed = trim_past_event_json(retention_days=days)
        self.stdout.write(
            self.style.SUCCESS(f"Successfully trimmed raw JSON on {trimmed} past event(s).")
        )
