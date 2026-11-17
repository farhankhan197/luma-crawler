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
    value = (url or "").strip()
    if not value:
        return ""

    # Repair common Luma variants and malformed saved targets such as
    # `https:event-slug`, which urlparse treats as an opaque URI.
    if value.startswith(("https:", "http:")) and "://" not in value:
        scheme, remainder = value.split(":", 1)
        remainder = remainder.lstrip("/")
        if remainder.lower().startswith(("luma.com/", "lu.ma/", "www.luma.com/")):
            value = f"{scheme}://{remainder}"
        else:
            value = f"{scheme}://luma.com/{remainder}"
    elif "://" not in value and value.startswith(("luma.com/", "lu.ma/", "www.luma.com/")):
        value = f"https://{value}"
    elif "://" not in value:
        value = f"https://luma.com/{value.lstrip('/')}"

    parsed = urlparse(value)
    scheme = (parsed.scheme or "https").lower()
    host = parsed.netloc.lower()
    host = re.sub(r":(443|80)$", "", host)
    if host in {"lu.ma", "www.lu.ma", "www.luma.com"}:
        host = "luma.com"
    else:
        host = _LU_MA_RE.sub("luma.com", host)
    path = parsed.path.rstrip("/")
    return urlunparse((scheme, host, path, "", "", ""))

def is_luma_url(url: str) -> bool:
    parsed = urlparse(url.lower())
    return parsed.netloc in ("luma.com", "www.luma.com", "lu.ma", "api.luma.com")

def is_api_url(url: str) -> bool:
    parsed = urlparse(url.lower())
    return parsed.netloc == "api.luma.com"

from crawler.parsers.classifier import (  # noqa: E402,F401
    PAGE_KIND_DISCOVER,
    PAGE_KIND_CITY,
    PAGE_KIND_CATEGORY,
    PAGE_KIND_EVENT,
    PAGE_KIND_HOST,
    PAGE_KIND_CALENDAR,
    PAGE_KIND_UNKNOWN,
    classify,
)

def classify_page(next_data: dict) -> str:
    """Classify a Luma page from its ``__NEXT_DATA__`` shape."""
    return classify(next_data)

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
