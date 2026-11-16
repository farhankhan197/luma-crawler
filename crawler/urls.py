"""
crawler/urls.py  — URL canonicalisation + page-type classification (REAL structure)

Real Luma __NEXT_DATA__ shape (discovered Nov 2026):
  All pages use:  props.pageProps.initialData
  Classification is done from initialData.kind AND initialData key presence.

  kind="event"           -> event page  (data at initialData.data)
  kind="discover-place"  -> city/place page  (data at initialData.data)
  kind absent, has "user" key -> host profile
  kind absent, has "places" key -> discover page
  kind="calendar"        -> calendar community page (TODO: confirm)
"""
from __future__ import annotations
import re
from urllib.parse import urlparse, urlunparse

_LU_MA_RE = re.compile(r"lu\.ma", re.IGNORECASE)

def canonicalise(url: str) -> str:
    url = url.strip()
    parsed = urlparse(url)
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    netloc = _LU_MA_RE.sub("luma.com", netloc)
    netloc = re.sub(r":(443|80)$", "", netloc)
    path = parsed.path.rstrip("/") or "/"
    return urlunparse((scheme, netloc, path, "", "", ""))

def is_luma_url(url: str) -> bool:
    parsed = urlparse(url.lower())
    return parsed.netloc in ("luma.com", "www.luma.com", "lu.ma", "api.luma.com")

def is_api_url(url: str) -> bool:
    parsed = urlparse(url.lower())
    return parsed.netloc == "api.luma.com"

PAGE_KIND_DISCOVER = "discover"
PAGE_KIND_CITY = "city"
PAGE_KIND_CATEGORY = "category"
PAGE_KIND_EVENT = "event"
PAGE_KIND_HOST = "host"
PAGE_KIND_CALENDAR = "calendar"
PAGE_KIND_UNKNOWN = "unknown"

def classify_page(next_data: dict) -> str:
    """
    Classify a Luma page from its __NEXT_DATA__ shape.

    Real structure (all pages):
      props.pageProps.initialData
        .kind  -> "event" | "discover-place" | "calendar" | None
        (other keys depend on page type)
    """
    if not next_data:
        return PAGE_KIND_UNKNOWN

    page_props = next_data.get("props", {}).get("pageProps", {})
    initial = page_props.get("initialData", {})

    # Current location/category discovery pages use pageProps.place,
    # pageProps.categoryPage, and pageProps.initialEvents.
    if isinstance(page_props.get("initialEvents"), list):
        if page_props.get("categoryPage"):
            return PAGE_KIND_CATEGORY
        if page_props.get("place"):
            return PAGE_KIND_CITY

    if not initial:
        return PAGE_KIND_UNKNOWN

    kind = initial.get("kind")

    if kind == "event":
        return PAGE_KIND_EVENT

    if kind == "discover-place":
        return PAGE_KIND_CITY

    if kind == "calendar":
        return PAGE_KIND_CALENDAR

    # Discover page: has 'places' and 'categories' lists
    if "places" in initial or "categories" in initial:
        return PAGE_KIND_DISCOVER

    # Host profile: has 'user' dict (no 'kind' key)
    if "user" in initial:
        return PAGE_KIND_HOST

    # Category page check
    if kind == "category":
        return PAGE_KIND_CATEGORY

    return PAGE_KIND_UNKNOWN

LUMA_BASE = "https://luma.com"
LUMA_API_BASE = "https://api.luma.com"

def event_url(slug: str) -> str:
    return f"{LUMA_BASE}/{slug}"

def host_url(username: str) -> str:
    return f"{LUMA_BASE}/user/{username}"

def calendar_url(slug: str) -> str:
    return f"{LUMA_BASE}/{slug}"

def discover_url() -> str:
    return f"{LUMA_BASE}/discover"

def paginated_events_api_url(cursor=None, category_id=None, city_id=None) -> str:
    params = []
    if cursor:
        params.append(f"cursor={cursor}")
    if category_id:
        params.append(f"category_id={category_id}")
    if city_id:
        params.append(f"city_id={city_id}")
    qs = "&".join(params)
    base = f"{LUMA_API_BASE}/discover/get-paginated-events"
    return f"{base}?{qs}" if qs else base
