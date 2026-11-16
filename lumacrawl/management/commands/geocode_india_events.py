"""Enrich Indian event locations with cached OpenStreetMap reverse geocoding."""
import time
from time import monotonic

import requests
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from lumacrawl.models import Event


NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"
VENUE_CATEGORIES = {
    "amenity", "building", "club", "craft", "education", "healthcare", "historic",
    "leisure", "office", "public_transport", "railway", "shop", "sport", "tourism",
}
OSM_ATTRIBUTION = "OpenStreetMap contributors, ODbL 1.0"


class Command(BaseCommand):
    help = "Fill missing India event addresses and named venues from coordinates."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=0, help="Maximum events to geocode (0 = all).")
        parser.add_argument("--delay", type=float, default=1.1, help="Seconds between requests (minimum 1.05).")

    def handle(self, *args, **options):
        provider = getattr(settings, "GEOCODER_PROVIDER", "none").strip().lower()
        if provider == "none":
            self.stdout.write("Geocoding disabled (GEOCODER_PROVIDER=none); no requests made.")
            return
        if provider != "nominatim":
            raise CommandError("GEOCODER_PROVIDER must be 'none' or 'nominatim'.")

        delay = options["delay"]
        if delay < 1.05:
            raise CommandError("--delay must be at least 1.05 seconds for the public Nominatim service.")
        if options["limit"] < 0:
            raise CommandError("--limit cannot be negative.")

        contact = getattr(settings, "CRAWLER_CONTACT_EMAIL", "admin@example.com")
        if not contact or contact == "admin@example.com" or "@" not in contact:
            raise CommandError(
                "Set CRAWLER_CONTACT_EMAIL to a truthful contact address before using Nominatim."
            )
        headers = {
            "User-Agent": f"LumaIndiaEventGeocoder/1.0 (mailto:{contact})",
            "Accept": "application/json",
        }
        candidates = Event.objects.filter(
            country__in=["IN", "India"], is_removed=False,
            lat__isnull=False, lng__isnull=False,
        ).order_by("id")

        cache = {}
        last_request_at = None
        fetched = cached = errors = 0
        processed = 0
        for event in candidates.iterator():
            if event.geocoded_at and event.geocoded_lat == event.lat and event.geocoded_lng == event.lng:
                continue
            if options["limit"] and processed >= options["limit"]:
                break
            processed += 1

            key = (round(event.lat, 6), round(event.lng, 6))
            if key in cache:
                result = cache[key]
                cached += 1
            else:
                if last_request_at is not None:
                    wait = delay - (monotonic() - last_request_at)
                    if wait > 0:
                        time.sleep(wait)
                try:
                    response = requests.get(
                        NOMINATIM_URL,
                        params={
                            "lat": event.lat,
                            "lon": event.lng,
                            "format": "jsonv2",
                            "addressdetails": 1,
                            "namedetails": 1,
                            "zoom": 18,
                        },
                        headers=headers,
                        timeout=30,
                    )
                    last_request_at = monotonic()
                    if response.status_code == 403:
                        raise CommandError(
                            "Nominatim returned 403 and denied this application. No lookup was stored; "
                            "configure a permitted geocoder before retrying."
                        )
                    response.raise_for_status()
                    payload = response.json()
                    result = payload if isinstance(payload, dict) and not payload.get("error") else {}
                    cache[key] = result
                    fetched += 1
                except (requests.RequestException, ValueError) as exc:
                    errors += 1
                    self.stderr.write(self.style.ERROR(f"{event.luma_id}: geocoding request failed: {exc}"))
                    continue

            address = result.get("display_name", "").strip()
            namedetails = result.get("namedetails") or {}
            name = (namedetails.get("name") or namedetails.get("name:en") or result.get("name") or "").strip()
            category = result.get("category", "")
            venue_name = name if name and category in VENUE_CATEGORIES else ""
            licence = result.get("licence") or OSM_ATTRIBUTION

            event.geocoded_address = address
            event.geocoded_venue_name = venue_name
            event.geocoding_source = licence[:255]
            event.geocoding_payload = result
            event.geocoded_at = timezone.now()
            event.geocoded_lat = event.lat
            event.geocoded_lng = event.lng
            event.save(update_fields=[
                "geocoded_address", "geocoded_venue_name", "geocoding_source",
                "geocoding_payload", "geocoded_at", "geocoded_lat", "geocoded_lng",
            ])

            if processed % 20 == 0:
                self.stdout.write(f"Processed {processed} events ({fetched} requests, {cached} cache hits).")

        self.stdout.write(self.style.SUCCESS(
            f"Geocoding complete: {processed} events, {fetched} requests, {cached} cache hits, {errors} errors."
        ))
