"""
crawler/pipelines.py
--------------------
Scrapy item pipelines.  Uses deferToThread so the synchronous Django ORM
does not block Twisted's event loop (selectreactor).

Scrapy 2.19+ requires process_item() to NOT take a spider argument when it
returns a Deferred. Using deferToThread here satisfies both requirements:
  - no blocking in Twisted loop
  - no spider arg in the static workers
"""
from __future__ import annotations
import logging

from scrapy.exceptions import DropItem

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# HostPipeline
# ---------------------------------------------------------------------------
class HostPipeline:
    """Upsert Host records from HostItem."""

    def process_item(self, item, spider):
        from crawler.items import HostItem
        if not isinstance(item, HostItem):
            return item
        return self._save_host(dict(item))

    @staticmethod
    def _save_host(data: dict) -> dict:
        from django.db import transaction
        from django.utils import timezone
        from lumacrawl.models import Host

        luma_id = data.get("luma_id")
        if not luma_id:
            logger.warning("HostPipeline: item missing luma_id, dropping")
            raise DropItem("Host missing luma_id")

        now = timezone.now()
        with transaction.atomic():
            host, created = Host.objects.update_or_create(
                luma_id=luma_id,
                defaults={
                    "kind": data.get("kind", "user"),
                    "slug": data.get("slug", ""),
                    "name": data.get("name", ""),
                    "bio": data.get("bio", ""),
                    "avatar_url": data.get("avatar_url", ""),
                    "website": data.get("website", ""),
                    "social_links": data.get("social_links", {}),
                    "timezone": data.get("timezone") or "",
                    "is_verified": data.get("is_verified"),
                    "joined_at": data.get("joined_at"),
                    "event_hosted_count": data.get("event_hosted_count"),
                    "event_attended_count": data.get("event_attended_count"),
                    "event_together_count": data.get("event_together_count"),
                    "raw_json": data.get("raw_json", {}),
                    "last_crawled_at": now,
                },
            )
            if created:
                host.first_seen_at = now
                host.save(update_fields=["first_seen_at"])

        action = "created" if created else "updated"
        logger.debug("HostPipeline: %s Host %s (%s)", action, luma_id, data.get("slug"))
        data["_host_pk"] = host.pk
        return data


# ---------------------------------------------------------------------------
# EventPipeline
# ---------------------------------------------------------------------------
class EventPipeline:
    """Upsert Event records and EventHost links from EventItem."""

    def process_item(self, item, spider):
        from crawler.items import EventItem
        if not isinstance(item, EventItem):
            return item
        return self._save_event(dict(item))

    @staticmethod
    def _save_event(data: dict) -> dict:
        from django.db import transaction
        from django.utils import timezone
        from lumacrawl.models import Event, EventSnapshot, Host, EventHost

        luma_id = data.get("luma_id")
        if not luma_id:
            logger.warning("EventPipeline: item missing luma_id, dropping")
            raise DropItem("Event missing luma_id")

        now = timezone.now()
        raw_json = data.get("raw_json", {})
        content_hash = Event.compute_hash(raw_json)

        # Resolve calendar FK
        calendar = None
        if data.get("calendar_luma_id"):
            calendar = Host.objects.filter(luma_id=data["calendar_luma_id"]).first()

        # Fetch old hash before update (for snapshot detection)
        old_hash = None
        try:
            old_hash = Event.objects.filter(luma_id=luma_id).values_list("content_hash", flat=True).first()
        except Exception:
            pass

        with transaction.atomic():
            event, created = Event.objects.update_or_create(
                luma_id=luma_id,
                defaults={
                    "slug": data.get("slug", ""),
                    "url": data.get("url", ""),
                    "name": data.get("name", ""),
                    "description": data.get("description", ""),
                    "start_at": data.get("start_at"),
                    "end_at": data.get("end_at"),
                    "timezone": data.get("timezone", ""),
                    "cover_url": data.get("cover_url", ""),
                    "visibility": data.get("visibility", ""),
                    "location_type": data.get("location_type", ""),
                    "venue_name": data.get("venue_name", ""),
                    "address": data.get("address", ""),
                    "city": data.get("city", ""),
                    "region": data.get("region", ""),
                    "country": data.get("country", ""),
                    "lat": data.get("lat"),
                    "lng": data.get("lng"),
                    "is_free": data.get("is_free"),
                    "price_min": data.get("price_min"),
                    "price_max": data.get("price_max"),
                    "currency": data.get("currency", ""),
                    "ticket_types": data.get("ticket_types", []),
                    "capacity": data.get("capacity"),
                    "is_sold_out": data.get("is_sold_out"),
                    "requires_approval": data.get("requires_approval"),
                    "categories": data.get("categories", []),
                    "tags": data.get("tags", []),
                    "calendar": calendar,
                    "raw_json": raw_json,
                    "content_hash": content_hash,
                    "last_seen_at": now,
                },
            )
            if created:
                event.first_seen_at = now
                event.save(update_fields=["first_seen_at"])

            # Write EventSnapshot only when content changed
            if not created and old_hash is not None and old_hash != content_hash:
                EventSnapshot.objects.create(
                    event=event,
                    content_hash=content_hash,
                    raw_json=raw_json,
                )
                logger.info("EventPipeline: snapshot written for %s (hash changed)", luma_id)
            elif created:
                # First snapshot
                EventSnapshot.objects.create(
                    event=event,
                    content_hash=content_hash,
                    raw_json=raw_json,
                )

            # Upsert EventHost links
            for host_ref in data.get("hosts", []):
                host_luma_id = host_ref.get("luma_id")
                if not host_luma_id:
                    continue
                host, _ = Host.objects.update_or_create(
                    luma_id=host_luma_id,
                    defaults={
                        "kind": host_ref.get("kind", "user"),
                        "slug": host_ref.get("slug", ""),
                        "name": host_ref.get("name", ""),
                        "bio": host_ref.get("bio", ""),
                        "avatar_url": host_ref.get("avatar_url", ""),
                        "website": host_ref.get("website", ""),
                        "social_links": host_ref.get("social_links", {}),
                        "timezone": host_ref.get("timezone", ""),
                        "is_verified": host_ref.get("is_verified"),
                        "joined_at": host_ref.get("joined_at"),
                        "event_hosted_count": host_ref.get("event_hosted_count"),
                        "event_attended_count": host_ref.get("event_attended_count"),
                        "event_together_count": host_ref.get("event_together_count"),
                        "raw_json": host_ref.get("raw_json", {}),
                        "first_seen_at": now,
                    },
                )
                role = host_ref.get("role", "host")
                EventHost.objects.update_or_create(
                    event=event, host=host,
                    defaults={"role": role},
                )

        action = "created" if created else "updated"
        logger.debug("EventPipeline: %s Event %s", action, luma_id)
        data["_event_pk"] = event.pk
        return data


# ---------------------------------------------------------------------------
# FrontierPipeline
# ---------------------------------------------------------------------------
class FrontierPipeline:
    """Write new CrawlTarget rows from FrontierItem."""

    def process_item(self, item, spider):
        from crawler.items import FrontierItem
        if not isinstance(item, FrontierItem):
            return item
        return self._save_target(dict(item))

    @staticmethod
    def _save_target(data: dict) -> dict:
        from crawler.urls import canonicalise
        from lumacrawl.models import CrawlTarget

        raw_url = str(data.get("url", "")).strip()
        if data.get("kind") == "event" and raw_url.startswith("https:") and not raw_url.startswith("https://"):
            raw_url = f"https://luma.com/{raw_url[len('https:'):].lstrip('/')}"
        elif data.get("kind") == "event" and not raw_url.startswith(("https://", "http://")):
            raw_url = f"https://luma.com/{raw_url.lstrip('/')}"
        url = canonicalise(raw_url)
        if not url:
            raise DropItem("FrontierItem missing url")

        discovered_from = None
        if data.get("discovered_from_url"):
            df_url = canonicalise(data["discovered_from_url"])
            discovered_from = CrawlTarget.objects.filter(url=df_url).first()

        target, created = CrawlTarget.objects.get_or_create(
            url=url,
            defaults={
                "kind": data.get("kind", "event"),
                "source": CrawlTarget.SOURCE_SEED if data.get("kind") in {"seed", "city", "category"} else CrawlTarget.SOURCE_DISCOVERED,
                "luma_id": data.get("luma_id", ""),
                "country": data.get("country", ""),
                "status": CrawlTarget.STATUS_PENDING,
                "priority": data.get("priority", 0),
                "depth": data.get("depth", 0),
                "discovered_from": discovered_from,
            },
        )
        # Refresh country metadata on targets that were seeded before the
        # India-only filter was added, without resetting their crawl status.
        country = data.get("country", "")
        updates = {}
        if country and target.country != country:
            updates["country"] = country
        kind = data.get("kind")
        if kind and target.kind != kind:
            updates["kind"] = kind
        if created:
            source = CrawlTarget.SOURCE_SEED if kind in {"seed", "city", "category"} else CrawlTarget.SOURCE_DISCOVERED
            updates["source"] = source
        if updates:
            CrawlTarget.objects.filter(pk=target.pk).update(**updates)
        return data
