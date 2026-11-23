"""
management command: export_events
Dump events to CSV or JSONL with optional filters.
"""
import csv
import json
import sys

from django.core.management.base import BaseCommand
from lumacrawl.models import Event


class Command(BaseCommand):
    help = "Export events to CSV or JSONL."

    def add_arguments(self, parser):
        parser.add_argument("--format", choices=["csv", "jsonl"], default="jsonl")
        parser.add_argument("--city", type=str, default="")
        parser.add_argument("--india-only", action="store_true", help="Export events located in India only.")
        parser.add_argument("--include-out-of-scope", action="store_true", help="Include events flagged as is_out_of_scope=True (default: False).")
        parser.add_argument("--from", dest="from_date", type=str, default="")
        parser.add_argument("--to", dest="to_date", type=str, default="")
        parser.add_argument("--output", type=str, default="", help="Output file path (default: stdout)")

    def handle(self, *args, **options):
        qs = Event.objects.filter(is_removed=False).order_by("start_at")
        if not options["include_out_of_scope"]:
            qs = qs.filter(is_out_of_scope=False)

        if options["city"]:
            qs = qs.filter(city__iexact=options["city"])
        if options["india_only"]:
            qs = qs.filter(country__in=["IN", "India"])
        if options["from_date"]:
            qs = qs.filter(start_at__gte=options["from_date"])
        if options["to_date"]:
            qs = qs.filter(start_at__lte=options["to_date"])

        output = open(options["output"], "w", encoding="utf-8-sig", newline="") if options["output"] else sys.stdout

        try:
            if options["format"] == "jsonl":
                for event in qs.iterator():
                    output.write(json.dumps(self._event_to_dict(event), default=str) + "\n")
            else:  # csv
                writer = csv.DictWriter(output, fieldnames=[
                    "name", "description", "start_at", "cover_url", "city", "lat", "lng",
                    "url", "venue_name", "address", "location_source",
                ])
                writer.writeheader()
                for event in qs.iterator():
                    writer.writerow({
                        "name": event.name,
                        "description": event.description,
                        "start_at": event.start_at,
                        "cover_url": event.cover_url,
                        "city": event.city,
                        "lat": event.lat,
                        "lng": event.lng,
                        "url": _event_url(event.url or event.slug),
                        "venue_name": event.venue_name or event.geocoded_venue_name,
                        "address": event.address or event.geocoded_address,
                        "location_source": event.geocoding_source or (
                            "Luma event data" if event.address or event.venue_name else ""
                        ),
                    })
        finally:
            if options["output"]:
                output.close()

        self.stdout.write(self.style.SUCCESS("Export complete."))

    @staticmethod
    def _event_to_dict(event: Event) -> dict:
        return {
            "luma_id": event.luma_id, "slug": event.slug, "url": event.url,
            "name": event.name, "description": event.description,
            "start_at": str(event.start_at), "end_at": str(event.end_at),
            "timezone": event.timezone, "city": event.city, "country": event.country,
            "lat": event.lat, "lng": event.lng, "is_free": event.is_free,
            "price_min": str(event.price_min) if event.price_min else None,
            "price_max": str(event.price_max) if event.price_max else None,
            "currency": event.currency, "is_sold_out": event.is_sold_out,
            "categories": event.categories, "tags": event.tags,
        }


def _event_url(value):
    value = (value or "").strip()
    if value.startswith(("https://", "http://")):
        return value
    return f"https://luma.com/{value.lstrip('/')}" if value else ""
