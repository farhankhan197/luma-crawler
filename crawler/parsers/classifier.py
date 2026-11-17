"""
crawler/parsers/classifier.py
-----------------------------
Decide a Luma page type from the shape of its ``__NEXT_DATA__`` payload,
not from its URL.

The real payloads captured for Spec 004 live in ``tests/fixtures/live/`` and
are documented in ``docs/luma_payloads.md``. The important shapes are:

  initialData.kind == "event"          -> event     (details at .data)
  initialData.kind == "calendar"       -> calendar  (profile at .data.calendar)
  initialData.kind == "discover-place" -> city      (details at .data)
  initialData.user                     -> profile   (no .kind)
  pageProps.categoryPage + initialEvents -> category
  pageProps.place + initialEvents        -> city
  initialData.places / .categories     -> discover landing

URLs are deliberately not consulted. Luma event and calendar slugs can look
identical, so a URL alone cannot prove a page's type.
"""
from __future__ import annotations

PAGE_KIND_DISCOVER = "discover"
PAGE_KIND_CITY = "city"
PAGE_KIND_CATEGORY = "category"
PAGE_KIND_EVENT = "event"
PAGE_KIND_HOST = "host"
PAGE_KIND_CALENDAR = "calendar"
PAGE_KIND_UNKNOWN = "unknown"

# How each page type maps onto a persistent crawl-target kind.
TARGET_KIND_BY_PAGE_KIND = {
    PAGE_KIND_EVENT: "event",
    PAGE_KIND_CALENDAR: "host_calendar",
    PAGE_KIND_HOST: "host_profile",
    PAGE_KIND_CITY: "city",
    PAGE_KIND_CATEGORY: "category",
}


def classify(next_data: dict) -> str:
    """Return the page kind for a parsed ``__NEXT_DATA__`` dictionary."""
    if not isinstance(next_data, dict) or not next_data:
        return PAGE_KIND_UNKNOWN

    page_props = next_data.get("props", {}).get("pageProps", {}) or {}

    # Current city and category pages render their events at pageProps level.
    if isinstance(page_props.get("initialEvents"), list):
        if page_props.get("categoryPage"):
            return PAGE_KIND_CATEGORY
        if page_props.get("place"):
            return PAGE_KIND_CITY

    initial = page_props.get("initialData", {}) or {}
    if not isinstance(initial, dict) or not initial:
        return PAGE_KIND_UNKNOWN

    kind = initial.get("kind")
    data = initial.get("data") if isinstance(initial.get("data"), dict) else {}

    if kind == "event":
        # Trust the kind, but require the event container when it is present
        # so a malformed page does not masquerade as an event.
        if "event" in data or data.get("api_id"):
            return PAGE_KIND_EVENT
        return PAGE_KIND_UNKNOWN

    if kind == "calendar":
        if "calendar" in data or data.get("api_id"):
            return PAGE_KIND_CALENDAR
        return PAGE_KIND_UNKNOWN

    if kind == "discover-place":
        return PAGE_KIND_CITY

    if kind == "category":
        return PAGE_KIND_CATEGORY

    if "places" in initial or "categories" in initial:
        return PAGE_KIND_DISCOVER

    if isinstance(initial.get("user"), dict):
        return PAGE_KIND_HOST

    return PAGE_KIND_UNKNOWN


def target_kind(page_kind: str) -> str:
    """Map a page kind to the crawl-target kind used for submissions."""
    return TARGET_KIND_BY_PAGE_KIND.get(page_kind, "")


def is_target_mismatch(declared_kind: str, page_kind: str) -> bool:
    """True when a submitted target's declared kind disagrees with its page."""
    expected = target_kind(page_kind)
    if not expected:
        return False
    return expected != declared_kind
