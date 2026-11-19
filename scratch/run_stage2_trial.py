"""scratch/run_stage2_trial.py

Audited Stage 2 Live Trial Runner for Spec 007A Historical Backfill.
Runs strictly against a copy of db.sqlite3 (scratch/stage2_trial.sqlite3).
"""
import json
import os
import sys
import time
from pathlib import Path

# Setup django environment
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django
django.setup()

from django.conf import settings
from django.db import connection
connection.close()

db_path = str((repo_root / "scratch" / "stage2_trial.sqlite3").resolve())
settings.DATABASES["default"]["NAME"] = db_path

import requests
from crawler.items import EventItem
from crawler.parsers.sweep import parse_sweep_response
from crawler.pipelines import EventPipeline
from crawler.settings import USER_AGENT
from lumacrawl.models import Event, Host

print("=== Stage 2 Live Trial Runner ===")
print(f"Target Database: {db_path}")
print(f"User-Agent: {USER_AGENT}")

# Verify User-Agent contains real contact email
expected_email = "farhankhan.code@gmail.com"
assert expected_email in USER_AGENT, f"User-Agent missing {expected_email}: {USER_AGENT}"

CALENDARS = [
    ("cal-Lql8E8GQGc2CgsE", "uhtend", "Uhtend (Mumbai)"),
    ("cal-E74MDlDKBaeAwXK", "genai-collective", "The AI Collective"),
    ("cal-dJITEHKdiSK8PhE", "odscai", "ODSC AI India"),
    ("cal-1lxz6OW5E0x1g7g", "CEDAT", "Founders & Investors Xplore"),
    ("cal-pGdMS95JBh7cdom", "bitshala", "Bitshala"),
    ("cal-upubTF0mhrcQmsA", "ai_house", "AI House"),
    ("cal-iRYNvJr9vGv1QhH", "MonadFoundation", "Monad Foundation Events"),
    ("cal-RnzTQXOxDIzD7SU", "nerdsroom", "Nerds Room"),
    ("cal-uGehuRT4LAl8LQ4", "Startup_Founders_Meetups", "Startup Founders Meetups"),
    ("cal-u1sYSKyXIOMD2so", "Startup_Ecosystem_Meetups", "Startup Ecosystem Meetups"),
]

PROFILES = [
    ("usr-EvB1hjnvLCjMLJG", "Akash_Akku", "Akash Akku"),
    ("usr-CXxlAg4eBtAOAsw", "uhtend", "Uhtend Organizer"),
    ("usr-W0QIRNpVwCr9HbJ", "aicollective", "The AI Collective Host"),
    ("usr-1JcyRKBIcWBcHsr", "bitshala", "Bitshala Organizer"),
    ("usr-Wqz6ZjyULQOKJSl", "rakeshhidevs", "Rakesh Kumar"),
    ("usr-rbJ0XieGwODFIU7", "deepak_chawla", "Deepak Chawla"),
    ("usr-46lv1QVdLiYH9CA", "CommunityMeetup", "CommunityMeetups"),
    ("usr-SiylGOwVOW0Wei6", "ajsai", "AJ Green"),
    ("usr-ZCkmsWxBcAsT6fT", "Cedat_Nexus", "CEDAT Nexus"),
    ("usr-BoXrPnH0F8mil8n", "polariscampus", "Polaris School of Technology"),
]

KNOWN_ENTRY_KEYS = {
    "api_id", "event", "calendar", "hosts", "ticket_info", "cover_image",
    "registration_availability", "featured_guests", "manager_info", "guest_info",
    "host_info", "waitlist_active", "featured_city", "calendar_api_id", "is_manager",
    "platform", "status", "submitted_by_user_api_id", "tags", "guest_count", "ticket_count",
}

KNOWN_EVENT_KEYS = {
    "api_id", "calendar_api_id", "cover_url", "end_at", "event_type", "hide_rsvp",
    "location_type", "name", "one_to_one", "recurrence_id", "show_guest_list",
    "social_image_url", "start_at", "timezone", "url", "user_api_id", "visibility",
    "virtual_info", "geo_address_info", "geo_address_visibility", "coordinate",
    "waitlist_enabled", "waitlist_status", "meeting_url", "zoom_meeting_url",
}

CHALLENGE_PATTERNS = [
    b"cf-browser-verification",
    b"challenge-running",
    b"turnstile",
    b"just a moment...",
    b"ddos-guard",
    b"security check",
    b"captcha",
]

HARD_CAP_REQUESTS = 40
MIN_DELAY_SECONDS = 5.0  # 0.2 RPS peak rate ceiling

event_pipeline = EventPipeline()
requests_log = []
unexpected_fields = set()
total_new_events = 0
total_known_events = 0
stopped_reason = None

session = requests.Session()
session.headers.update({
    "User-Agent": USER_AGENT,
    "Accept": "application/json",
})

target_queue = []
for cal_id, slug, name in CALENDARS:
    target_queue.append({
        "kind": "calendar",
        "api_id": cal_id,
        "slug": slug,
        "name": name,
        "url_template": "https://api.luma.com/calendar/get-items?calendar_api_id={api_id}&period=past",
    })

for usr_id, slug, name in PROFILES:
    target_queue.append({
        "kind": "profile",
        "api_id": usr_id,
        "slug": slug,
        "name": name,
        "url_template": "https://api.luma.com/user/profile/events-hosting?user_api_id={api_id}&period=past",
    })

print(f"Total Targets Loaded: {len(target_queue)} (10 calendars, 10 profiles)")
print(f"Trial Policy: Hard cap {HARD_CAP_REQUESTS} requests, max 2 pages/target, delay {MIN_DELAY_SECONDS}s between calls.")

trial_start_time = time.perf_counter()

for t_idx, target in enumerate(target_queue, 1):
    if len(requests_log) >= HARD_CAP_REQUESTS:
        stopped_reason = f"Hard cap of {HARD_CAP_REQUESTS} requests reached."
        break

    if stopped_reason:
        break

    print(f"\n--- [{t_idx}/{len(target_queue)}] Target: {target['kind']} {target['api_id']} ({target['slug']}) ---")

    current_cursor = None
    target_cursor_behavior = {"page1": None, "page2": None}

    for page_num in (1, 2):
        if len(requests_log) >= HARD_CAP_REQUESTS:
            stopped_reason = f"Hard cap of {HARD_CAP_REQUESTS} requests reached before page {page_num}."
            break

        if page_num > 1 and not current_cursor:
            # No next page to fetch
            break

        # Build URL
        base_url = target["url_template"].format(api_id=target["api_id"])
        url = f"{base_url}&pagination_cursor={current_cursor}" if current_cursor else base_url

        # Rate limiter sleep
        if requests_log:
            time.sleep(MIN_DELAY_SECONDS)

        req_num = len(requests_log) + 1
        t_req_start = time.perf_counter()

        try:
            print(f"Request #{req_num}: GET {url}")
            resp = session.get(url, timeout=15)
            latency_ms = (time.perf_counter() - t_req_start) * 1000.0
        except Exception as exc:
            stopped_reason = f"Network exception on request #{req_num}: {exc}"
            requests_log.append({
                "req_num": req_num,
                "target": target["slug"],
                "kind": target["kind"],
                "api_id": target["api_id"],
                "page": page_num,
                "url": url,
                "status_code": 0,
                "latency_ms": (time.perf_counter() - t_req_start) * 1000.0,
                "error": str(exc),
            })
            break

        req_entry = {
            "req_num": req_num,
            "target": target["slug"],
            "kind": target["kind"],
            "api_id": target["api_id"],
            "page": page_num,
            "url": url,
            "status_code": resp.status_code,
            "latency_ms": round(latency_ms, 2),
            "events_returned": 0,
            "new_events": 0,
            "known_events": 0,
            "has_more": False,
            "next_cursor": None,
        }
        requests_log.append(req_entry)

        # Condition (4): Stop on 429, 403, or repeated 400
        if resp.status_code in (429, 403):
            stopped_reason = f"CRITICAL: HTTP {resp.status_code} received on {url}. Stopping trial immediately."
            print(stopped_reason)
            break

        if resp.status_code >= 400:
            stopped_reason = f"HTTP error {resp.status_code} on {url}. Stopping trial."
            print(stopped_reason)
            break

        # Check content type
        content_type = resp.headers.get("Content-Type", "")
        if "application/json" not in content_type:
            stopped_reason = f"Non-JSON response ({content_type}) on {url}. Stopping trial."
            print(stopped_reason)
            break

        # Check challenge page patterns
        body_lower = resp.content[:4096].lower()
        if any(pat in body_lower for pat in CHALLENGE_PATTERNS):
            stopped_reason = f"Challenge / block page pattern detected on {url}. Stopping trial."
            print(stopped_reason)
            break

        # Parse JSON
        try:
            data = resp.json()
        except Exception as exc:
            stopped_reason = f"JSON decode failure on {url}: {exc}. Stopping trial."
            print(stopped_reason)
            break

        # Check unexpected payload fields
        if isinstance(data, dict):
            for k in data.keys():
                if k not in ("entries", "has_more", "next_cursor"):
                    unexpected_fields.add(f"root.{k}")
            for entry in data.get("entries", []):
                if isinstance(entry, dict):
                    for k in entry.keys():
                        if k not in KNOWN_ENTRY_KEYS:
                            unexpected_fields.add(f"entry.{k}")
                    event_dict = entry.get("event")
                    if isinstance(event_dict, dict):
                        for k in event_dict.keys():
                            if k not in KNOWN_EVENT_KEYS:
                                unexpected_fields.add(f"event.{k}")

        # Parse with Stage 1 sweep parser
        try:
            route = "calendar" if target["kind"] == "calendar" else "profile"
            parsed_result = parse_sweep_response(data, route, is_backfilled=True)
        except Exception as exc:
            stopped_reason = f"Parser failure on {url}: {exc}. Stopping trial."
            print(stopped_reason)
            break

        events = parsed_result.get("events", [])
        has_more = parsed_result.get("has_more", False)
        next_cursor = parsed_result.get("next_cursor")

        req_entry["events_returned"] = len(events)
        req_entry["has_more"] = has_more
        req_entry["next_cursor"] = next_cursor

        page_key = f"page{page_num}"
        target_cursor_behavior[page_key] = {
            "has_more": has_more,
            "next_cursor": (next_cursor[:20] + "...") if next_cursor else None,
        }

        # Count new vs known events and persist (NO snowball following)
        p_new = 0
        p_known = 0
        for ev in events:
            luma_id = ev.get("luma_id")
            if not luma_id:
                continue
            is_known = Event.objects.filter(luma_id=luma_id).exists()
            if is_known:
                p_known += 1
            else:
                p_new += 1

            # Persist event item into trial database copy
            item = EventItem()
            for field in EventItem.fields:
                if field in ev:
                    item[field] = ev[field]
            item["source_url"] = url
            item["is_backfilled"] = True
            event_pipeline.process_item(item, None)

        req_entry["new_events"] = p_new
        req_entry["known_events"] = p_known
        total_new_events += p_new
        total_known_events += p_known

        print(
            f"  -> Status {resp.status_code} ({latency_ms:.1f}ms) | Events: {len(events)} "
            f"(New: {p_new}, Known: {p_known}) | has_more: {has_more} | cursor: {bool(next_cursor)}"
        )

        current_cursor = next_cursor if has_more else None

trial_duration = time.perf_counter() - trial_start_time

# Save report
report_data = {
    "trial_summary": {
        "user_agent": USER_AGENT,
        "database": db_path,
        "total_requests": len(requests_log),
        "hard_cap": HARD_CAP_REQUESTS,
        "stopped_reason": stopped_reason or "Completed target list normally within budget.",
        "trial_duration_seconds": round(trial_duration, 2),
        "total_events_returned": total_new_events + total_known_events,
        "new_events_found": total_new_events,
        "already_known_events": total_known_events,
        "unexpected_fields_count": len(unexpected_fields),
        "unexpected_fields": sorted(list(unexpected_fields)),
    },
    "requests": requests_log,
}

report_path = repo_root / "docs" / "stage2-trial-report.json"
with open(report_path, "w", encoding="utf-8") as f:
    json.dump(report_data, f, indent=2)

print("\n=== Trial Complete ===")
print(f"Total Requests Issued: {len(requests_log)} / {HARD_CAP_REQUESTS}")
print(f"Total Duration: {trial_duration:.2f}s")
print(f"Total Events Found: {total_new_events + total_known_events} (New: {total_new_events}, Known: {total_known_events})")
print(f"Unexpected Payload Fields: {len(unexpected_fields)}")
if unexpected_fields:
    print(f"  Fields: {sorted(list(unexpected_fields))}")
print(f"Trial Report Saved: {report_path}")
if stopped_reason:
    print(f"STOP REASON: {stopped_reason}")
