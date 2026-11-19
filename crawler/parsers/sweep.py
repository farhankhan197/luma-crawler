"""
crawler/parsers/sweep.py
------------------------
Parse the two host-sweep JSON routes captured live in Spec 004:

  GET https://api.luma.com/calendar/get-items
      ?calendar_api_id=cal-...&period=future|past
      &pagination_limit=20&pagination_cursor=<next_cursor>

  GET https://api.luma.com/user/profile/events-hosting
      ?user_api_id=usr-...&period=future|past
      &pagination_limit=20&pagination_cursor=<next_cursor>

Both return ``{"entries": [...], "has_more": bool, "next_cursor": str|null}``.
A list entry carries only part of the event, so records built here are marked
``partial`` and their event detail page is queued by the spider.
"""
from __future__ import annotations

from crawler.parsers.event import _extract_host_ref, _parse_dt, _first, _float_or_none
from crawler.urls import normalize_country


def _clean_price(val):
    if val is None:
        return None
    if isinstance(val, dict):
        if "cents" in val and val["cents"] is not None:
            try:
                return float(val["cents"]) / 100.0
            except (TypeError, ValueError):
                pass
        for key in ("price", "amount", "cost"):
            if val.get(key) is not None:
                return _clean_price(val[key])
        return None
    try:
        return float(str(val).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def parse_list_entry(entry: dict, discovered_via: str, *, is_backfilled: bool = False) -> dict | None:
    """Turn one calendar/profile list entry into a partial event record."""
    if not isinstance(entry, dict):
        return None
    event = entry.get("event") if isinstance(entry.get("event"), dict) else {}
    luma_id = _first(event, "api_id", "id")
    if not luma_id:
        return None

    geo = event.get("geo_address_info") or event.get("geo_address_json") or {}
    coordinate = event.get("coordinate") or geo.get("place_coordinate") or {}
    ticket = entry.get("ticket_info") or {}
    calendar = entry.get("calendar") if isinstance(entry.get("calendar"), dict) else {}
    hosts = entry.get("hosts") if isinstance(entry.get("hosts"), list) else []
    creator_id = event.get("user_api_id") or calendar.get("personal_user_api_id")

    host_refs = []
    for host in hosts:
        if not isinstance(host, dict):
            continue
        ref = _extract_host_ref(host)
        if creator_id:
            ref["role"] = "creator" if ref.get("luma_id") == creator_id else "co-host"
        host_refs.append(ref)

    slug = _first(event, "url", "slug") or ""
    return {
        "luma_id": luma_id,
        "slug": slug,
        "url": f"https://luma.com/{slug}" if slug else "",
        "name": _first(event, "name", "title") or "",
        "description": "",
        "start_at": _parse_dt(_first(event, "start_at") or entry.get("start_at")),
        "end_at": _parse_dt(_first(event, "end_at")),
        "timezone": _first(event, "timezone") or "",
        "cover_url": _first(event, "cover_url") or "",
        "visibility": _first(event, "visibility") or "",
        "location_type": _first(event, "location_type", "event_type") or "",
        "venue_name": _first(geo, "description", "address") or "",
        "address": _first(geo, "full_address", "address") or "",
        "city": _first(geo, "city") or "",
        "region": _first(geo, "region") or "",
        "country": normalize_country(_first(geo, "country_code", "country") or ""),
        "lat": _float_or_none(_first(coordinate, "latitude", "lat") or _first(event, "latitude", "lat")),
        "lng": _float_or_none(_first(coordinate, "longitude", "lng") or _first(event, "longitude", "lng")),
        "is_free": ticket.get("is_free"),
        "price_min": _clean_price(ticket.get("price")),
        "price_max": _clean_price(ticket.get("max_price")),
        "currency": (ticket.get("price") if isinstance(ticket.get("price"), dict) else {}).get("currency", "") or ticket.get("currency", ""),
        "ticket_types": [],
        "capacity": None,
        "is_sold_out": ticket.get("is_sold_out"),
        "requires_approval": ticket.get("require_approval"),
        "categories": [],
        "tags": entry.get("tags") or [],
        "calendar_luma_id": _first(calendar, "api_id") or _first(event, "calendar_api_id"),
        "calendar": calendar or None,
        "hosts": host_refs,
        "discovered_via": discovered_via,
        "partial": True,
        "is_backfilled": is_backfilled,
        "raw_json": entry,
    }


def parse_sweep_response(api_response: dict, discovered_via: str, *, is_backfilled: bool = False) -> dict:
    """Parse one page of a host-sweep response."""
    entries = api_response.get("entries") or []
    events = []
    for entry in entries:
        parsed = parse_list_entry(entry, discovered_via, is_backfilled=is_backfilled)
        if parsed:
            events.append(parsed)
    return {
        "events": events,
        "has_more": bool(api_response.get("has_more")),
        "next_cursor": api_response.get("next_cursor"),
    }
