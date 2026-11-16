"""
crawler/parsers/discover.py  — Real Luma discover + city + API parser (Nov 2026)

Discover real structure:
  props.pageProps.initialData  (no .kind)
    .places -> [{place:{api_id, slug, name, ...}, events:[...], ...}]
    .categories -> [{api_id, category:{name, slug, ...}, event_count}]
    .calendars -> [{calendar:{api_id, slug, name, ...}}]

City/place real structure:
  props.pageProps.initialData.kind = "discover-place"
  props.pageProps.initialData.data -> place data
"""
from __future__ import annotations
import logging
from typing import Any

logger = logging.getLogger(__name__)


def parse_discover(next_data: dict) -> dict:
    page_props = next_data.get("props", {}).get("pageProps", {})
    initial = page_props.get("initialData", {})

    cities, categories, events = [], [], []

    # Current /discover/{place}/{category} pages expose event listings here.
    for ev in _as_list(page_props.get("initialEvents")):
        stub = _event_stub(ev)
        if stub.get("luma_id"):
            events.append(stub)

    # Places -> cities
    for place_entry in _as_list(initial.get("places")):
        if not isinstance(place_entry, dict):
            continue
        p = place_entry.get("place", place_entry)
        if isinstance(p, dict) and p.get("slug"):
            timezone = str(p.get("timezone") or "")
            country = ("IN" if timezone == "Asia/Kolkata" or timezone.startswith("Asia/Calcutta")
                       else _first(p.get("location") or {}, "country_code", "country") or "")
            cities.append({
                "slug": p.get("slug"),
                "api_id": p.get("api_id", ""),
                "name": p.get("name", ""),
                "country": country,
            })
        # Events embedded in this place
        for ev in _as_list(place_entry.get("events")):
            stub = _event_stub(ev)
            if stub.get("luma_id"):
                events.append(stub)

    # Featured place events
    featured = initial.get("featured_place", {})
    if isinstance(featured, dict):
        for ev in _as_list(featured.get("events")):
            stub = _event_stub(ev)
            if stub.get("luma_id") and stub not in events:
                events.append(stub)

    # Categories
    for cat_entry in _as_list(initial.get("categories")):
        if not isinstance(cat_entry, dict):
            continue
        c = cat_entry.get("category", cat_entry)
        if isinstance(c, dict) and c.get("api_id"):
            categories.append({
                "slug": c.get("slug") or c.get("api_id", "").replace("cat-", ""),
                "api_id": c.get("api_id", ""),
                "name": c.get("name", ""),
            })

    # Calendars/communities on discover page
    for cal_entry in _as_list(initial.get("calendars")):
        if not isinstance(cal_entry, dict):
            continue
        cal = cal_entry.get("calendar", {})
        if cal.get("slug"):
            cities.append({  # Treat as seeds (calendar pages)
                "slug": cal.get("slug"),
                "api_id": cal.get("api_id", ""),
                "name": cal.get("name", ""),
                "_is_calendar": True,
            })

    return {"cities": cities, "categories": categories, "events": events}


def parse_paginated_events_api(api_response: dict) -> dict:
    entries = api_response.get("entries", api_response.get("events", []))
    events = []
    for item in entries:
        if isinstance(item, dict):
            stub = _event_stub(item)
            if stub.get("luma_id"):
                events.append(stub)
    return {
        "events": events,
        "has_more": bool(api_response.get("has_more")),
        "next_cursor": api_response.get("next_cursor"),
    }


def parse_city_page(next_data: dict) -> dict:
    page_props = next_data.get("props", {}).get("pageProps", {})
    initial = page_props.get("initialData", {})
    data = initial.get("data", {}) or page_props.get("place", {})

    # Place info
    city = {
        "api_id": data.get("api_id", ""),
        "slug": data.get("slug", ""),
        "name": data.get("name", ""),
    }

    # Events from place data
    events = []
    for ev in [*_as_list(page_props.get("initialEvents")), *_as_list(data.get("events"))]:
        stub = _event_stub(ev)
        if stub.get("luma_id"):
            events.append(stub)
    # Also check nested featured events
    for ev in _as_list(data.get("featured_events")):
        stub = _event_stub(ev)
        if stub.get("luma_id"):
            events.append(stub)

    return {"city": city, "events": events}


def _event_stub(e: dict) -> dict:
    """Extract minimal event info. Handles nested .event key."""
    inner = e.get("event", e) if isinstance(e, dict) else {}
    wrapper = e if isinstance(e, dict) else {}
    geo = (inner.get("geo_address_info") or inner.get("geo_address_json") or inner.get("geo")
           or wrapper.get("geo_address_info") or wrapper.get("geo_address_json") or wrapper.get("geo") or {})
    location = inner.get("location") or wrapper.get("location") or {}
    return {
        "luma_id": _first(inner, "api_id", "id"),
        "slug": _first(inner, "slug") or "",
        "url": _first(inner, "url") or "",
        "name": _first(inner, "name", "title") or "",
        "country": (_first(location, "country_code", "country") or
                    _first(geo, "country_code", "country") or
                    _first(inner, "country_code", "country") or
                    _first(wrapper, "country_code", "country") or ""),
    }


def _first(d: dict, *keys) -> Any:
    for k in keys:
        v = d.get(k)
        if v is not None:
            return v
    return None


def _as_list(v) -> list:
    if v is None: return []
    if isinstance(v, list): return v
    return [v]
