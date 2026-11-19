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
    if host == "api.luma.com":
        from urllib.parse import parse_qsl, urlencode
        query_params = sorted(parse_qsl(parsed.query))
        return urlunparse((scheme, host, path, "", urlencode(query_params), ""))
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
    """Discover paging URL using the parameter names from the page bundle."""
    params = []
    if city_id:
        params.append(f"discover_place_api_id={city_id}")
    if category_id:
        params.append(f"discover_category_api_id={category_id}")
    if cursor:
        params.append(f"pagination_cursor={cursor}")
    qs = "&".join(params)
    base = f"{LUMA_API_BASE}/discover/get-paginated-events"
    return f"{base}?{qs}" if qs else base


def host_sweep_api_url(route: str, api_id: str, period: str, cursor=None, limit: int = 20) -> str:
    """Build a calendar or profile sweep URL.

    ``route`` is ``"calendar"`` or ``"profile"``; ``period`` is ``"future"`` or
    ``"past"``. The cursor is the ``next_cursor`` from the previous response.
    """
    from urllib.parse import urlencode

    if route == "calendar":
        path = f"{LUMA_API_BASE}/calendar/get-items"
        params = {"calendar_api_id": api_id}
    elif route in ("profile", "user"):
        path = f"{LUMA_API_BASE}/user/profile/events-hosting"
        params = {"user_api_id": api_id}
    else:
        raise ValueError(f"Unknown host sweep route: {route!r}")

    params["period"] = period
    params["pagination_limit"] = limit
    if cursor:
        params["pagination_cursor"] = cursor
    return f"{path}?{urlencode(params)}"


def normalize_country(country: str | None) -> str:
    """Normalize raw country strings/aliases to uppercase 2-letter ISO alpha-2 codes."""
    if not country:
        return ""
    val = str(country).strip()
    c = val.casefold()
    if c in {"in", "india", "bharat", "भारत"}:
        return "IN"
    if c in {"us", "usa", "united states", "united states of america"}:
        return "US"
    if c in {"uk", "united kingdom", "great britain", "gb"}:
        return "GB"
    if c in {"ae", "uae", "united arab emirates"}:
        return "AE"
    if c in {"sg", "singapore"}:
        return "SG"
    if c in {"ca", "canada"}:
        return "CA"
    if c in {"de", "germany", "deutschland"}:
        return "DE"
    if len(val) == 2 and val.isalpha():
        return val.upper()
    return val

