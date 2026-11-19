"""
crawler/parsers/host.py  — Real Luma host/calendar parser (Nov 2026)

Host page real structure:
  props.pageProps.initialData  (no .kind field)
    .user -> {api_id, avatar_url, bio_short, first_name, last_name, username, ...}
    .hosted_events -> [{api_id, event:{...}, calendar:{...}, hosts:[...]}]
    .event_hosted_count
    .event_attended_count
"""
from __future__ import annotations

import logging
from datetime import UTC
from typing import Any

import dateutil.parser

from crawler.parsers.social import extract_social_links

logger = logging.getLogger(__name__)


def parse_host(next_data: dict, *, api_data=None, open_graph=None) -> dict:
    partial = False
    page_props = next_data.get("props", {}).get("pageProps", {})
    initial = page_props.get("initialData", {})

    user_raw = initial.get("user", {}) or api_data or {}
    if isinstance(user_raw, dict) and "user" in user_raw and isinstance(user_raw["user"], dict):
        user_raw = user_raw["user"]
    if not user_raw:
        partial = True

    # Events: may be under initialData.hosted_events or similar
    events_raw = (
        initial.get("hosted_events") or
        initial.get("events") or
        user_raw.get("events") or
        []
    )
    if isinstance(events_raw, dict):
        events_raw = events_raw.get("entries", list(events_raw.values()))

    # Social links: for user profiles, retain strictly Instagram handle/link
    # to attribute organizers in Instagram posts; drop all other platforms (PII minimization)
    social_links_all = extract_social_links(user_raw)
    whitelisted_socials = {}
    if "instagram" in social_links_all:
        whitelisted_socials["instagram"] = social_links_all["instagram"]
    elif user_raw.get("instagram_handle"):
        whitelisted_socials["instagram"] = f"https://instagram.com/{user_raw['instagram_handle'].lstrip('@')}"

    name = (user_raw.get("name") or
            " ".join(filter(None, [user_raw.get("first_name",""), user_raw.get("last_name","")])).strip())

    result = {
        "luma_id": _first(user_raw, "api_id", "id", "user_id"),
        "kind": "user",
        "slug": _first(user_raw, "username", "slug", "handle") or "",
        "name": name,
        "bio": _first(user_raw, "bio_short", "bio", "about", "description") or "",
        "avatar_url": _first(user_raw, "avatar_url", "photo_url") or "",
        "website": _first(user_raw, "website", "website_url") or "",
        "social_links": whitelisted_socials,
        # Strictly empty dictionary for user profiles per Spec 007A privacy rules
        "raw_json": {},
        "partial": partial,
        "timezone": user_raw.get("timezone") or "",
        "is_verified": user_raw.get("is_verified"),
        "joined_at": None,
        "event_hosted_count": _int_or_none(initial.get("event_hosted_count")),
        "event_attended_count": None,
        "event_together_count": None,
        "events": [_extract_event_stub(e) for e in events_raw if isinstance(e, dict)],
    }

    if open_graph and not result.get("name"):
        result["name"] = open_graph.get("title", "")
        result["partial"] = True

    return result


def parse_calendar(next_data: dict, *, api_data=None) -> dict:
    """Parse a Luma calendar/community page.

    Real captured shape: ``initialData.kind == "calendar"`` with the calendar
    profile under ``initialData.data.calendar`` and the server-rendered upcoming
    list under ``initialData.data.upcoming``.
    """
    partial = False
    page_props = next_data.get("props", {}).get("pageProps", {})
    initial = page_props.get("initialData", {})
    data = initial.get("data", {}) if isinstance(initial.get("data"), dict) else {}

    cal_raw = (data.get("calendar") or initial.get("calendar") or
               page_props.get("calendar") or api_data or {})
    if not cal_raw:
        partial = True

    events_raw = (
        (data.get("upcoming") or {}).get("entries") or
        initial.get("events") or
        initial.get("hosted_events") or
        cal_raw.get("events") or
        []
    )
    if isinstance(events_raw, dict):
        events_raw = events_raw.get("entries", [])

    personal_calendar_luma_id = None
    if cal_raw.get("is_personal") and cal_raw.get("personal_user_api_id"):
        # A personal calendar page is owned by a user; keep the owner id so the
        # profile route can be linked, but this page remains a calendar.
        personal_calendar_luma_id = cal_raw.get("personal_user_api_id")

    return {
        "luma_id": _first(cal_raw, "api_id", "id"),
        "kind": "calendar",
        "slug": _first(cal_raw, "slug", "handle", "username") or "",
        "name": _first(cal_raw, "name", "title") or "",
        "bio": _first(cal_raw, "description_short", "description", "about") or "",
        "avatar_url": _first(cal_raw, "avatar_url", "logo_url", "cover_image_url", "cover_url") or "",
        "website": _first(cal_raw, "website") or "",
        "social_links": extract_social_links(cal_raw),
        "timezone": _first(cal_raw, "timezone") or "",
        "is_verified": cal_raw.get("is_verified"),
        "raw_json": cal_raw,
        "partial": partial,
        "personal_calendar_luma_id": personal_calendar_luma_id,
        "events": [_extract_event_stub(e) for e in events_raw if isinstance(e, dict)],
    }


def _extract_event_stub(e: dict) -> dict:
    # Events may be nested under .event key
    inner = e.get("event", e)
    geo = (inner.get("geo_address_info") or inner.get("geo_address_json")
           or inner.get("geo") or e.get("geo_address_info") or
           e.get("geo_address_json") or e.get("geo") or {})
    return {
        "luma_id": _first(inner, "api_id", "id", "event_id"),
        "slug": _first(inner, "slug", "url_slug") or "",
        "url": _first(inner, "url", "event_url") or "",
        "name": _first(inner, "name", "title") or "",
        "country": (geo.get("country_code") or geo.get("country") or
                    inner.get("country_code") or inner.get("country") or
                    e.get("country_code") or e.get("country") or ""),
    }


def _first(d: dict, *keys) -> Any:
    for k in keys:
        v = d.get(k)
        if v is not None:
            return v
    return None


def _parse_dt(value):
    if not value:
        return None
    try:
        dt = dateutil.parser.parse(value) if isinstance(value, str) else value
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt
    except (TypeError, ValueError, OverflowError):
        return None


def _int_or_none(value):
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
