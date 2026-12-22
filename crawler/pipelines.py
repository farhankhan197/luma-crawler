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

from crawler.parsers.sweep import _clean_price
from crawler.urls import normalize_country

from scrapy.exceptions import DropItem

logger = logging.getLogger(__name__)


IDENTITY_FIELDS = {"luma_id", "slug", "url", "cover_url", "avatar_url", "website", "content_hash", "cursor"}


def _sanitize_for_model(model_cls, values: dict) -> tuple[dict, int]:
    """Truncate descriptive string fields; drop and log (never trim) IDs, URLs, and slugs."""
    from django.db import models as dj_models

    cleaned = {}
    truncated_count = 0
    for key, val in values.items():
        if isinstance(val, str):
            try:
                field = model_cls._meta.get_field(key)
            except Exception:
                field = None
            if field is not None and isinstance(field, (dj_models.CharField, dj_models.URLField, dj_models.SlugField)):
                max_len = getattr(field, "max_length", None)
                if max_len and len(val) > max_len:
                    if key in IDENTITY_FIELDS:
                        logger.warning(
                            "%s: dropping item because identity field %s length %d exceeds max_length %d",
                            model_cls.__name__, key, len(val), max_len,
                        )
                        raise DropItem(f"{model_cls.__name__} overlong {key} ({len(val)} > {max_len})")
                    val = val[:max_len]
                    truncated_count += 1
        cleaned[key] = val
    return cleaned, truncated_count


# ---------------------------------------------------------------------------
# HostPipeline
# ---------------------------------------------------------------------------
class HostPipeline:
    """Upsert Host records from HostItem."""

    def process_item(self, item, spider):
        from django.db import DataError
        from crawler.items import HostItem
        if not isinstance(item, HostItem):
            return item
        try:
            saved = self._save_host(dict(item))
            if spider is not None and saved.get("_truncated") and hasattr(spider, "_truncated_items"):
                spider._truncated_items += 1
            return saved
        except DropItem:
            if spider is not None and hasattr(spider, "_dropped_items"):
                spider._dropped_items += 1
            raise
        except DataError as exc:
            logger.warning("HostPipeline: dropping item due to DataError (%s): %s", item.get("luma_id"), exc)
            if spider is not None and hasattr(spider, "_dropped_items"):
                spider._dropped_items += 1
            raise DropItem(f"Host {item.get('luma_id')} DataError: {exc}") from exc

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
            existing = Host.objects.filter(luma_id=luma_id).first()
            if existing and (existing.excluded or existing.opted_out):
                logger.info("HostPipeline: keeping excluded host %s cleared", luma_id)
                data["_host_pk"] = existing.pk
                return data
            raw_json = data.get("raw_json", {}) or {}
            is_restricted = bool(existing and existing.is_restricted) or (raw_json.get("access_level") == "member-only")
            host_defaults, trunc = _sanitize_for_model(Host, {
                "luma_id": luma_id,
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
                "raw_json": raw_json,
                "is_restricted": is_restricted,
                "last_crawled_at": now,
            })
            clean_luma_id = host_defaults.pop("luma_id")
            host, created = Host.objects.update_or_create(
                luma_id=clean_luma_id,
                defaults=host_defaults,
            )
            data["_truncated"] = bool(trunc)
            if created:
                host.first_seen_at = now
                host.save(update_fields=["first_seen_at"])

            personal_calendar_id = data.get("personal_calendar_luma_id")
            if personal_calendar_id:
                calendar = Host.objects.filter(luma_id=personal_calendar_id).first()
                if calendar and host.personal_calendar_id != calendar.pk:
                    host.personal_calendar = calendar
                    host.save(update_fields=["personal_calendar"])

        action = "created" if created else "updated"
        logger.debug("HostPipeline: %s Host %s (%s)", action, luma_id, data.get("slug"))
        data["_host_pk"] = host.pk
        return data


# ---------------------------------------------------------------------------
# EventPipeline
# ---------------------------------------------------------------------------
class EventPipeline:
    """Upsert Event records and EventHost links from EventItem."""

    # List records do not carry these fields. A partial record must never wipe
    # richer data captured by the event detail page.
    PARTIAL_PRESERVE = (
        "description", "ticket_types", "capacity", "categories", "tags",
        "currency", "venue_name", "address", "region", "cover_url",
        "requires_approval",
    )

    def open_spider(self, spider):
        if spider is not None:
            spider._pipeline_counting = True

    def process_item(self, item, spider):
        from django.db import DataError
        from crawler.items import EventItem
        if not isinstance(item, EventItem):
            return item
        from django.conf import settings
        scope = getattr(spider, "scope", getattr(settings, "CRAWLER_SCOPE", "IN"))
        data = dict(item)
        online_event_rule = getattr(spider, "online_event_rule", None) or getattr(settings, "CRAWLER_ONLINE_EVENT_RULE", "strict")
        if not self._is_event_in_scope(data, scope, online_event_rule):
            logger.info("EventPipeline: dropping out-of-scope event %s under scope=%s, online_rule=%s", data.get("luma_id"), scope, online_event_rule)
            raise DropItem(f"Event {data.get('luma_id')} outside scope {scope}")
        try:
            saved = self._save_event(data)
        except DropItem as exc:
            if spider is not None and hasattr(spider, "_dropped_items"):
                spider._dropped_items += 1
            raise
        except DataError as exc:
            logger.warning("EventPipeline: dropping event %s due to DataError: %s", data.get("luma_id"), exc)
            if spider is not None and hasattr(spider, "_dropped_items"):
                spider._dropped_items += 1
            raise DropItem(f"Event {data.get('luma_id')} DataError: {exc}") from exc
        if spider is not None and saved.get("_truncated") and hasattr(spider, "_truncated_items"):
            spider._truncated_items += 1
        if spider is not None and hasattr(spider, "_new_events"):
            luma_id = saved.get("luma_id")
            if saved.get("_created"):
                spider._new_events += 1
            elif saved.get("_changed"):
                seen = getattr(spider, "_seen_updated_event_ids", None)
                if seen is None or luma_id not in seen:
                    if seen is not None and luma_id:
                        seen.add(luma_id)
                    spider._changed_events += 1
        return saved

    @classmethod
    def _is_event_in_scope(cls, data: dict, scope: str, online_event_rule: str = "strict") -> bool:
        """Check if an event matches the active scope ('IN' or 'ALL').

        Rules:
        - ALL: save every event regardless of country.
        - IN:
          - Save events whose country normalizes to 'IN'.
          - Drop events with explicit non-empty country != 'IN'.
          - Online events (no country or location_type == 'online'):
            - strict: keep ONLY if the event's own timezone is Asia/Kolkata or Asia/Calcutta.
            - host_based: keep if timezone is Asia/Kolkata or Asia/Calcutta OR if host/calendar
              is already in the DB as India-based.
        """
        if scope == "ALL":
            return True

        from crawler.urls import normalize_country
        country = normalize_country(data.get("country") or "")
        if country == "IN":
            return True
        if country:
            return False

        tz = (data.get("timezone") or "").strip().lower()
        if tz in ("asia/kolkata", "asia/calcutta"):
            return True

        if online_event_rule == "strict":
            return False

        from lumacrawl.models import Host
        cal_id = data.get("calendar_luma_id")
        if cal_id:
            cal = Host.objects.filter(luma_id=cal_id).first()
            if cal and cal.is_india_based():
                return True

        for h in data.get("hosts") or []:
            h_id = h.get("luma_id") if isinstance(h, dict) else getattr(h, "luma_id", None)
            if h_id:
                host_obj = Host.objects.filter(luma_id=h_id).first()
                if host_obj and host_obj.is_india_based():
                    return True

        return False

    @classmethod
    def _save_event(cls, data: dict) -> dict:
        from django.db import transaction
        from django.utils import timezone
        from lumacrawl.models import Event, EventSnapshot

        luma_id = data.get("luma_id")
        if not luma_id:
            logger.warning("EventPipeline: item missing luma_id, dropping")
            raise DropItem("Event missing luma_id")

        now = timezone.now()
        raw_json = data.get("raw_json", {})
        content_hash = Event.compute_hash(raw_json)
        partial = bool(data.get("partial"))
        existing = Event.objects.filter(luma_id=luma_id).first()
        old_hash = existing.content_hash if existing else None
        discovered_via = data.get("discovered_via") or ""

        calendar, cal_trunc = cls._resolve_calendar(data, now)
        defaults, ev_trunc = cls._event_defaults(data, partial, existing, calendar, now)
        # Validate identity luma_id without trimming
        _sanitize_for_model(Event, {"luma_id": luma_id})
        data["_truncated"] = bool(cal_trunc or ev_trunc)

        with transaction.atomic():
            event, created = Event.objects.update_or_create(
                luma_id=luma_id,
                defaults=defaults,
            )
            if created:
                event.first_seen_at = now
                event.save(update_fields=["first_seen_at"])
            # Provenance is set on first sight and never overwritten.
            if discovered_via and not event.discovered_via:
                event.discovered_via = discovered_via
                event.save(update_fields=["discovered_via"])

            # Snapshots are written only when the content hash changes.
            if old_hash is None or old_hash != content_hash:
                EventSnapshot.objects.create(
                    event=event,
                    content_hash=content_hash,
                    raw_json=raw_json,
                )

            cls._upsert_host_links(event, data.get("hosts") or [], now)
            cls._link_personal_calendar(data, event, now)

        action = "created" if created else "updated"
        logger.debug("EventPipeline: %s Event %s", action, luma_id)
        data["_event_pk"] = event.pk
        data["_created"] = created
        data["_changed"] = bool(not created and old_hash is not None and old_hash != content_hash)
        return data

    @classmethod
    def _event_defaults(cls, data, partial, existing, calendar, now):
        from lumacrawl.models import Event
        description = data.get("description", "") or ""
        if partial:
            # A list record cannot prove the description is empty.
            if existing and not description:
                description = existing.description
            status = existing.description_status if existing else Event.DESCRIPTION_BLANK
        else:
            status = Event.DESCRIPTION_PRESENT if description.strip() else Event.DESCRIPTION_CONFIRMED_EMPTY

        defaults = {
            "slug": data.get("slug", "") or (existing.slug if existing else ""),
            "url": data.get("url", "") or (existing.url if existing else ""),
            "name": data.get("name", "") or (existing.name if existing else ""),
            "description": description,
            "description_status": status,
            "start_at": data.get("start_at") if data.get("start_at") is not None else getattr(existing, "start_at", None),
            "end_at": data.get("end_at") if data.get("end_at") is not None else getattr(existing, "end_at", None),
            "timezone": data.get("timezone", "") or (existing.timezone if existing else ""),
            "cover_url": data.get("cover_url", "") or (existing.cover_url if existing else ""),
            "visibility": data.get("visibility", "") or (existing.visibility if existing else ""),
            "location_type": data.get("location_type", "") or (existing.location_type if existing else ""),
            "venue_name": data.get("venue_name", "") or (existing.venue_name if existing else ""),
            "address": data.get("address", "") or (existing.address if existing else ""),
            "city": data.get("city", "") or (existing.city if existing else ""),
            "region": data.get("region", "") or (existing.region if existing else ""),
            "country": normalize_country(data.get("country", "") or (existing.country if existing else "")),
            "lat": data.get("lat") if data.get("lat") is not None else getattr(existing, "lat", None),
            "lng": data.get("lng") if data.get("lng") is not None else getattr(existing, "lng", None),
            "is_free": data.get("is_free") if data.get("is_free") is not None else getattr(existing, "is_free", None),
            "price_min": _clean_price(data.get("price_min")) if data.get("price_min") is not None else getattr(existing, "price_min", None),
            "price_max": _clean_price(data.get("price_max")) if data.get("price_max") is not None else getattr(existing, "price_max", None),
            "currency": data.get("currency", "") or (existing.currency if existing else ""),
            "ticket_types": data.get("ticket_types") or (existing.ticket_types if existing else []),
            "capacity": data.get("capacity") if data.get("capacity") is not None else getattr(existing, "capacity", None),
            "is_sold_out": data.get("is_sold_out") if data.get("is_sold_out") is not None else getattr(existing, "is_sold_out", None),
            "requires_approval": data.get("requires_approval") if data.get("requires_approval") is not None else getattr(existing, "requires_approval", None),
            "categories": data.get("categories") or (existing.categories if existing else []),
            "tags": data.get("tags") or (existing.tags if existing else []),
            "calendar": calendar or (existing.calendar if existing else None),
            "raw_json": data.get("raw_json", {}) if (not partial or existing is None) else (existing.raw_json if existing else {}),
            "content_hash": cls._content_hash(data, partial, existing),
            "is_partial": partial,
            "is_backfilled": bool(data.get("is_backfilled")) or bool(getattr(existing, "is_backfilled", False)),
            "last_seen_at": now,
        }
        return _sanitize_for_model(Event, defaults)

    @staticmethod
    def _content_hash(data, partial, existing):
        from lumacrawl.models import Event
        if partial and existing and existing.raw_json:
            # Keep the detail hash until the detail page is fetched, so a list
            # refresh does not look like a content change.
            return existing.content_hash
        return Event.compute_hash(data.get("raw_json", {}))

    @classmethod
    def _resolve_calendar(cls, data, now):
        from lumacrawl.models import CrawlTarget, Host
        from crawler.urls import host_sweep_api_url

        calendar_data = data.get("calendar") if isinstance(data.get("calendar"), dict) else None
        luma_id = data.get("calendar_luma_id") or (calendar_data or {}).get("api_id")
        if not luma_id:
            return None, 0

        existing = Host.objects.filter(luma_id=luma_id).first()
        if existing and (existing.excluded or existing.opted_out):
            return existing, 0

        cal_defaults, cal_trunc = _sanitize_for_model(Host, {
            "luma_id": str(luma_id),
            "kind": Host.KIND_CALENDAR,
            "slug": (calendar_data or {}).get("slug") or "",
            "name": (calendar_data or {}).get("name") or "",
            "bio": (calendar_data or {}).get("description_short") or "",
            "avatar_url": (calendar_data or {}).get("avatar_url") or "",
            "timezone": (calendar_data or {}).get("timezone") or "",
            "raw_json": calendar_data or {},
        })
        clean_cal_id = cal_defaults.pop("luma_id")
        calendar, cal_created = Host.objects.update_or_create(
            luma_id=clean_cal_id,
            defaults=cal_defaults,
        )
        if cal_created:
            cal_name = (calendar.name or "").strip().lower()
            is_personal = bool((calendar_data or {}).get("personal_user_api_id")) or cal_name == "personal"
            if not is_personal and not (calendar.excluded or calendar.opted_out or calendar.is_restricted):
                if not CrawlTarget.objects.filter(kind=CrawlTarget.KIND_CALENDAR_HISTORY, luma_id=calendar.luma_id).exists():
                    CrawlTarget.objects.get_or_create(
                        url=host_sweep_api_url("calendar", calendar.luma_id, "past", limit=20),
                        defaults={
                            "kind": CrawlTarget.KIND_CALENDAR_HISTORY,
                            "source": CrawlTarget.SOURCE_DISCOVERED,
                            "luma_id": calendar.luma_id,
                            "country": "IN",
                            "status": CrawlTarget.STATUS_PENDING,
                            "priority": -10,
                        },
                    )
        return calendar, cal_trunc

    @classmethod
    def _upsert_host_links(cls, event, host_refs, now):
        from lumacrawl.models import Host, EventHost

        role_priority = {
            EventHost.ROLE_CREATOR: 4,
            EventHost.ROLE_CALENDAR_OWNER: 3,
            EventHost.ROLE_COHOST: 2,
            EventHost.ROLE_HOST: 1,
        }
        for host_ref in host_refs:
            host_luma_id = host_ref.get("luma_id")
            if not host_luma_id:
                continue
            existing_host = Host.objects.filter(luma_id=host_luma_id).first()
            if existing_host and (existing_host.excluded or existing_host.opted_out):
                # Keep the opt-out: link the event but never repopulate fields.
                host = existing_host
                created = False
            else:
                h_defaults, _ = _sanitize_for_model(Host, {
                    "luma_id": str(host_luma_id),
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
                })
                clean_hid = h_defaults.pop("luma_id")
                host, created = Host.objects.update_or_create(
                    luma_id=clean_hid,
                    defaults=h_defaults,
                )
            if created and not host.first_seen_at:
                host.first_seen_at = now
                host.save(update_fields=["first_seen_at"])

            role = host_ref.get("role") or EventHost.ROLE_HOST
            link, link_created = EventHost.objects.get_or_create(
                event=event, host=host, defaults={"role": role},
            )
            if not link_created and role_priority.get(role, 0) > role_priority.get(link.role, 0):
                link.role = role
                link.save(update_fields=["role"])

    @staticmethod
    def _link_personal_calendar(data, event, now):
        """Link a calendar to its owner when the payload reveals one."""
        from lumacrawl.models import Host

        calendar_data = data.get("calendar") if isinstance(data.get("calendar"), dict) else {}
        owner_id = calendar_data.get("personal_user_api_id")
        if not owner_id or not event.calendar_id:
            return
        owner = Host.objects.filter(luma_id=owner_id).first()
        if owner and owner.kind == Host.KIND_USER and owner.personal_calendar_id != event.calendar_id:
            owner.personal_calendar = event.calendar
            owner.save(update_fields=["personal_calendar"])



# ---------------------------------------------------------------------------
# FrontierPipeline
# ---------------------------------------------------------------------------
class FrontierPipeline:
    """Write new CrawlTarget rows from FrontierItem."""

    def process_item(self, item, spider):
        from django.db import DataError
        from crawler.items import FrontierItem
        if not isinstance(item, FrontierItem):
            return item
        try:
            saved = self._save_target(dict(item))
            if spider is not None and saved.get("_truncated") and hasattr(spider, "_truncated_items"):
                spider._truncated_items += 1
            return saved
        except DropItem:
            if spider is not None and hasattr(spider, "_dropped_items"):
                spider._dropped_items += 1
            raise
        except DataError as exc:
            logger.warning("FrontierPipeline: dropping target due to DataError (%s): %s", item.get("url"), exc)
            if spider is not None and hasattr(spider, "_dropped_items"):
                spider._dropped_items += 1
            raise DropItem(f"FrontierItem {item.get('url')} DataError: {exc}") from exc

    @staticmethod
    def _save_target(data: dict) -> dict:
        from django.db import transaction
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

        luma_id = data.get("luma_id") or ""
        if luma_id:
            from lumacrawl.models import Host
            from django.db.models import Q
            if Host.objects.filter(luma_id=luma_id).filter(Q(excluded=True) | Q(is_restricted=True)).exists():
                logger.info("FrontierPipeline: dropping target for excluded/restricted host %s", luma_id)
                return data

        discovered_from = None
        if data.get("discovered_from_url"):
            df_url = canonicalise(data["discovered_from_url"])
            discovered_from = CrawlTarget.objects.filter(url=df_url).first()

        kind = data.get("kind", "event")
        existing = None
        if luma_id:
            existing = CrawlTarget.objects.filter(kind=kind, luma_id=luma_id).first()
        with transaction.atomic():
            if existing is not None:
                target, created = existing, False
                t_trunc = 0
            else:
                t_defaults, t_trunc = _sanitize_for_model(CrawlTarget, {
                    "url": url,
                    "kind": kind,
                    "source": CrawlTarget.SOURCE_SEED if kind in {"seed", "city", "category"} else CrawlTarget.SOURCE_DISCOVERED,
                    "luma_id": luma_id,
                    "country": normalize_country(data.get("country") or ""),
                    "status": CrawlTarget.STATUS_PENDING,
                    "priority": data.get("priority", 0),
                    "depth": data.get("depth", 0),
                    "cursor": data.get("cursor", "") or "",
                    "cursor_resets": data.get("cursor_resets", 0) or 0,
                    "discovered_from": discovered_from,
                })
                clean_url = t_defaults.pop("url")
                target, created = CrawlTarget.objects.get_or_create(
                    url=clean_url,
                    defaults=t_defaults,
                )
        # Refresh country metadata on targets that were seeded before the
        # India-only filter was added, without resetting their crawl status.
        country = normalize_country(data.get("country", ""))
        updates = {}
        if country and target.country != country:
            updates["country"] = country
        kind = data.get("kind")
        if kind and target.kind != kind:
            updates["kind"] = kind
        if data.get("cursor") and target.cursor != data["cursor"]:
            updates["cursor"] = data["cursor"]
        if data.get("cursor_resets") is not None and target.cursor_resets != data["cursor_resets"]:
            updates["cursor_resets"] = data["cursor_resets"]
        if created:
            source = CrawlTarget.SOURCE_SEED if kind in {"seed", "city", "category"} else CrawlTarget.SOURCE_DISCOVERED
            updates["source"] = source
        if data.get("requeue") and not created and target.status in {
            CrawlTarget.STATUS_DONE, CrawlTarget.STATUS_FAILED, CrawlTarget.STATUS_BLOCKED,
        }:
            updates.update(
                status=CrawlTarget.STATUS_PENDING,
                next_attempt_at=None,
                attempts=0,
            )
        u_trunc = 0
        if updates:
            updates, u_trunc = _sanitize_for_model(CrawlTarget, updates)
            CrawlTarget.objects.filter(pk=target.pk).update(**updates)
        data["_truncated"] = bool(t_trunc or u_trunc)
        return data
