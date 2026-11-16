"""
scratch/fetch_fixtures.py
--------------------------
Step Zero: fetch real Luma pages politely and save __NEXT_DATA__ as fixtures.
Run ONCE before coding parsers to discover real field paths.

Usage:
    python scratch/fetch_fixtures.py

Requirements: requests, beautifulsoup4, lxml (all in requirements.txt)

Politeness settings:
  - Truthful User-Agent with contact email from env
  - 2-second delay between requests
  - Robots.txt noted (not enforced by requests, but see NOTE below)
  - Does NOT solve CAPTCHAs or use headless browsers

NOTE: Check https://luma.com/robots.txt before running and honour any
Disallow rules. This script does NOT auto-fetch robots.txt; review it manually.
"""
import json
import os
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
CONTACT_EMAIL = os.environ.get("CRAWLER_CONTACT_EMAIL", "your@email.com")
USER_AGENT = f"LumaResearchCrawler/1.0 (+mailto:{CONTACT_EMAIL})"
HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
DELAY = 2.0  # seconds between requests

FIXTURES_DIR = Path(__file__).parent.parent / "tests" / "fixtures"
FIXTURES_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# URLs to fetch (edit as needed)
# ---------------------------------------------------------------------------
URLS = {
    "discover": "https://luma.com/discover",
    # After fetching discover, manually paste a real event slug here:
    "event": "https://luma.com/REPLACE_WITH_REAL_EVENT_SLUG",
    # And a real host username:
    "host": "https://luma.com/user/REPLACE_WITH_REAL_USERNAME",
    # And a real calendar slug:
    "calendar": "https://luma.com/REPLACE_WITH_REAL_CALENDAR_SLUG",
}


def fetch(url: str) -> str | None:
    """Fetch a URL politely. Return HTML or None on failure."""
    print(f"Fetching {url} ...")
    try:
        resp = requests.get(url, headers=HEADERS, timeout=30, allow_redirects=True)
        print(f"  → {resp.status_code} ({len(resp.content)} bytes)")
        if resp.status_code == 200:
            return resp.text
        elif resp.status_code in (403, 429):
            print(f"  BLOCKED: {resp.status_code}. Stopping to respect the site.")
            sys.exit(1)
        else:
            print(f"  Unexpected status: {resp.status_code}")
            return None
    except requests.RequestException as exc:
        print(f"  ERROR: {exc}")
        return None


def extract_next_data(html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    tag = soup.find("script", id="__NEXT_DATA__")
    if tag and tag.string:
        return json.loads(tag.string)
    return {}


def save_fixture(name: str, data: dict) -> None:
    path = FIXTURES_DIR / f"{name}.json"
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"  Saved → {path}")


def print_top_paths(data: dict, prefix: str = "", depth: int = 0, max_depth: int = 3) -> None:
    """Print first few key paths to help discover field names."""
    if depth > max_depth or not isinstance(data, dict):
        return
    for key, value in list(data.items())[:5]:
        path = f"{prefix}.{key}" if prefix else key
        vtype = type(value).__name__
        vpreview = str(value)[:60] if not isinstance(value, (dict, list)) else ""
        print(f"    {path}  [{vtype}]  {vpreview}")
        if isinstance(value, dict):
            print_top_paths(value, path, depth + 1, max_depth)
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            print_top_paths(value[0], f"{path}[0]", depth + 1, max_depth)


def main():
    print("=" * 60)
    print("Luma Fixture Fetcher — Step Zero")
    print(f"User-Agent: {USER_AGENT}")
    print("=" * 60)
    print()
    print("REMINDER: Review https://luma.com/robots.txt first!")
    print("          Honour all Disallow rules before running a full crawl.")
    print()

    for name, url in URLS.items():
        if "REPLACE_WITH" in url:
            print(f"Skipping {name}: URL not configured (edit this script)")
            print()
            continue

        html = fetch(url)
        if not html:
            print()
            continue

        # Save raw HTML
        html_path = FIXTURES_DIR / f"{name}_raw.html"
        html_path.write_text(html, encoding="utf-8")
        print(f"  HTML saved → {html_path}")

        # Extract and save __NEXT_DATA__
        next_data = extract_next_data(html)
        if next_data:
            save_fixture(name, next_data)
            print(f"  Top-level keys in pageProps:")
            page_props = next_data.get("props", {}).get("pageProps", {})
            print_top_paths(page_props)
        else:
            print(f"  WARNING: No __NEXT_DATA__ found for {name}")

        print()
        time.sleep(DELAY)

    print("Done. Update docs/luma_payloads.md with the real field paths found above.")


if __name__ == "__main__":
    main()
