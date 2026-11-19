"""
crawler/parsers/event.py  — Real Luma event parser (Nov 2026)

Real structure:
  props.pageProps.initialData.kind = "event"
  props.pageProps.initialData.data  -> full event dict (60+ keys)
    .api_id, .event.name, .event.start_at, .event.end_at ...
    
  Hosts are at initialData.data.hosts[] with:
    .api_id, .username (or .name), .avatar_url, .role
    
  Note: event details may be nested under .event sub-dict OR flat in .data
"""
from __future__ import annotations
import logging
from datetime import datetime, timezone as dt_timezone
from typing import Any

import dateutil.parser

from crawler.parsers.social import extract_social_links

logger = logging.getLogger(__name__)


def parse_event(next_data: dict, *, api_data=None, open_graph=None, ld_json=None, spark_description="") -> dict:
    partial = False
    page_props = next_data.get("props", {}).get("pageProps", {})
    initial = page_props.get("initialData", {})
    data_raw = initial.get("data", {})

    # Event details may be nested under .event or flat in data_raw
    event_raw = data_raw.get("event", data_raw) if isinstance(data_raw, dict) else {}

    if not event_raw and api_data:
        event_raw = api_data.get("event", api_data)
        partial = True

    # Hosts
    hosts_raw = data_raw.get("hosts", event_raw.get("hosts", []))
    if isinstance(hosts_raw, dict):
        hosts_raw = list(hosts_raw.values())
    creator_id = event_raw.get("user_api_id") or (data_raw.get("calendar") or {}).get("personal_user_api_id")

    def _host_refs(items):
        refs = []
        for item in items:
            if not isinstance(item, dict):
                continue
            ref = _extract_host_ref(item)
            if creator_id:
                ref["role"] = "creator" if ref.get("luma_id") == creator_id else "co-host"
            refs.append(ref)
        return refs

    host_refs = _host_refs(hosts_raw)

    # Location
    # Luma currently uses geo_address_info for event location; retain older
    # geo_address_json/geo shapes for existing payloads.
    geo = (event_raw.get("geo_address_info") or event_raw.get("geo_address_json")
           or event_raw.get("geo") or {})
    location = event_raw.get("location") or {}

    # Ticket types
    ticket_types = data_raw.get("ticket_types") or event_raw.get("ticket_types") or []
    if not isinstance(ticket_types, list):
        ticket_types = []

    price_info = _extract_price(ticket_types, event_raw)

    # Calendar
    calendar_raw = data_raw.get("calendar") or event_raw.get("calendar") or {}

    # luma_id — try multiple paths
    luma_id = (_first(data_raw, "api_id") or
               _first(event_raw, "api_id", "id"))

    result = {
        "luma_id": luma_id,
        "slug": _first(event_raw, "slug", "url") or "",
        "url": _first(event_raw, "url", "event_url") or "",
        "name": _first(event_raw, "name", "title") or "",
        "description": spark_description.strip() or extract_event_description(data_raw),
        "start_at": _parse_dt(_first(data_raw, "start_at") or _first(event_raw, "start_at", "starts_at")),
        "end_at": _parse_dt(_first(data_raw, "end_at") or _first(event_raw, "end_at", "ends_at")),
        "timezone": _first(event_raw, "timezone", "time_zone") or "",
        "cover_url": _first(event_raw, "cover_url", "header_image") or "",
        "visibility": _first(event_raw, "visibility", "access_type") or "public",
        "location_type": _first(event_raw, "location_type", "event_type") or "",
        "venue_name": (_first(location, "name") or _first(event_raw, "venue_name") or ""),
        "address": (_first(location, "address", "full_address") or
                   _first(geo, "address", "full_address") or
                   _first(event_raw, "address") or ""),
        "city": (_first(location, "city") or _first(geo, "city_state") or
                _first(event_raw, "city") or ""),
        "region": _first(location, "region", "state") or "",
        "country": (_first(location, "country_code", "country") or
                   _first(geo, "country_code", "country") or
                   _first(event_raw, "country_code", "country") or ""),
        "lat": _float_or_none(_first(geo, "lat", "latitude") or _first(event_raw.get("coordinate") or {}, "latitude") or _first(location, "latitude") or _first(event_raw, "latitude", "lat")),
        "lng": _float_or_none(_first(geo, "lng", "longitude") or _first(event_raw.get("coordinate") or {}, "longitude") or _first(location, "longitude") or _first(event_raw, "longitude", "lng")),
        "is_free": _bool_or_none(_first(event_raw, "is_free", "free")),
        "price_min": price_info["min"],
        "price_max": price_info["max"],
        "currency": price_info["currency"],
        "ticket_types": ticket_types,
        "capacity": _int_or_none(_first(event_raw, "capacity", "max_attendees")),
        "is_sold_out": _bool_or_none(_first(event_raw, "sold_out", "is_sold_out")),
        "requires_approval": _bool_or_none(_first(event_raw, "requires_approval", "approval_required")),
        "categories": _as_list(_first(event_raw, "categories", "category")),
        "tags": _as_list(_first(event_raw, "tags")),
        "calendar_luma_id": _first(calendar_raw, "api_id", "id") if calendar_raw else None,
        "calendar": calendar_raw or None,
        "calendar_slug": _first(calendar_raw, "slug") if calendar_raw else None,
        "hosts": host_refs,
        "raw_json": data_raw,
        "partial": partial,
    }

    # Fill gaps from page metadata even when structured data already has a name.
    if open_graph:
        fallback_used = False
        if not result.get("name"):
            result["name"] = open_graph.get("title", "")
            fallback_used = fallback_used or bool(result["name"])
        if not result.get("description"):
            result["description"] = open_graph.get("description", "")
            fallback_used = fallback_used or bool(result["description"])
        if not result.get("cover_url"):
            result["cover_url"] = open_graph.get("image", "")
            fallback_used = fallback_used or bool(result["cover_url"])
        if fallback_used:
            result["partial"] = True

    if ld_json:
        for block in ld_json:
            if block.get("@type") == "Event":
                if not result.get("name"):
                    result["name"] = block.get("name", "")
                if not result.get("description"):
                    result["description"] = block.get("description", "")
                if not result.get("start_at"):
                    result["start_at"] = _parse_dt(block.get("startDate"))
                if not result.get("cover_url"):
                    result["cover_url"] = block.get("image", "")
                result["partial"] = True
                break

    return result


def extract_event_description(data_raw: dict) -> str:
    """Read plain or rich-text event descriptions from Luma's event payload."""
    if not isinstance(data_raw, dict):
        return ""
    event_raw = data_raw.get("event", data_raw)
    if not isinstance(event_raw, dict):
        event_raw = {}

    direct = _first(event_raw, "description", "about") or _first(data_raw, "description", "about")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    if isinstance(direct, dict):
        direct_text = _rich_text_to_plain(direct)
        if direct_text:
            return direct_text

    mirror = _first(event_raw, "description_mirror") or _first(data_raw, "description_mirror")
    return _rich_text_to_plain(mirror)


def _rich_text_to_plain(value) -> str:
    """Flatten Luma's ProseMirror description document into readable text."""
    chunks = []

    def visit(node):
        if isinstance(node, list):
            for child in node:
                visit(child)
            return
        if not isinstance(node, dict):
            return
        node_type = node.get("type")
        if node_type == "text":
            chunks.append(node.get("text", ""))
            return
        if node_type in {"hard_break", "horizontal_rule"}:
            chunks.append("\n")
            return
        if node_type == "list_item":
            chunks.append("• ")
        visit(node.get("content", []))
        if node_type in {"paragraph", "heading", "list_item", "blockquote", "code_block"}:
            chunks.append("\n\n")

    visit(value)
    lines = [line.rstrip() for line in "".join(chunks).splitlines()]
    cleaned = []
    blank_pending = False
    for line in lines:
        if line.strip():
            if blank_pending and cleaned:
                cleaned.append("")
            cleaned.append(line.strip())
            blank_pending = False
        else:
            blank_pending = True
    return "\n".join(cleaned).strip()


def _extract_host_ref(h: dict) -> dict:
    name = (h.get("name") or
            " ".join(filter(None, [h.get("first_name",""), h.get("last_name","")])).strip())
    return {
        "luma_id": _first(h, "api_id", "id", "user_id"),
        "slug": _first(h, "username", "slug", "handle") or "",
        "name": name,
        "bio": _first(h, "bio_short", "bio", "about") or "",
        "avatar_url": _first(h, "avatar_url", "photo_url") or "",
        "website": _first(h, "website", "website_url") or "",
        "social_links": extract_social_links(h),
        "timezone": _first(h, "timezone", "time_zone") or "",
        "is_verified": _first(h, "is_verified", "verified"),
        "joined_at": _parse_dt(_first(h, "joined_at", "created_at")),
        "event_hosted_count": _int_or_none(_first(h, "event_hosted_count", "hosted_event_count")),
        "event_attended_count": _int_or_none(_first(h, "event_attended_count", "attended_event_count")),
        "event_together_count": _int_or_none(_first(h, "event_together_count", "event_count")),
        "role": _first(h, "role") or "host",
        "kind": "user",
        "raw_json": h,
    }


def _extract_price(ticket_types: list, event_raw: dict) -> dict:
    prices, currency = [], ""
    for t in ticket_types:
        if isinstance(t, dict):
            price = t.get("price") or t.get("amount") or t.get("cost")
            if price is not None:
                try:
                    prices.append(float(str(price).replace(",", "")))
                except (TypeError, ValueError):
                    pass
            currency = currency or t.get("currency", "")
    currency = currency or _first(event_raw, "currency") or ""
    return {
        "min": min(prices) if prices else None,
        "max": max(prices) if prices else None,
        "currency": currency,
    }


def _first(d: dict, *keys) -> Any:
    for k in keys:
        v = d.get(k)
        if v is not None:
            return v
    return None

def _parse_dt(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        ts = value / 1000 if value > 1e10 else value
        return datetime.fromtimestamp(ts, tz=dt_timezone.utc)
    if isinstance(value, str):
        try:
            return dateutil.parser.parse(value).astimezone(dt_timezone.utc)
        except (TypeError, ValueError, OverflowError):
            return None
    return None

def _float_or_none(v) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None

def _int_or_none(v) -> int | None:
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None

def _bool_or_none(v) -> bool | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.lower() in ("true", "yes", "1")
    return bool(v)

def _as_list(v) -> list:
    if v is None:
        return []
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        return [v] if v else []
    return [v]
