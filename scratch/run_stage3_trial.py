"""scratch/run_stage3_trial.py

Audited Stage 3 Live Trial Runner for Spec 007A Historical Backfill.
Runs strictly against a fresh sandbox copy of db.sqlite3 (scratch/stage3_trial.sqlite3).

Execution Rules:
  - Calendars first
  - Snowball on (child relations enqueued up to depth 2)
  - Optional snowball country/region filter: IN (India-scope only)
  - Depth limit: 2
  - Hard cap: 200 requests
  - Stop immediately on 429, 403, repeated 400, non-JSON or challenge page, or parse crash
  - Report full table + growth in hosts and events
"""
import datetime
import json
import os
import shutil
import sqlite3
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
from django.utils import timezone
connection.close()

# 1. Fresh copy of db.sqlite3 -> scratch/stage3_trial.sqlite3
stage3_db = repo_root / "scratch" / "stage3_trial.sqlite3"
prod_db = repo_root / "db.sqlite3"

print("=== Stage 3 Live Trial Runner ===")
print(f"Creating fresh sandbox copy: {stage3_db} ...")
if stage3_db.exists():
    stage3_db.unlink()
shutil.copy2(prod_db, stage3_db)

# Verify sandbox DB integrity
chk = sqlite3.connect(str(stage3_db))
integrity = chk.execute("PRAGMA integrity_check").fetchone()[0]
chk.close()
assert integrity == "ok", f"Stage 3 sandbox integrity check failed: {integrity}"
print(f"Sandbox copy created successfully. PRAGMA integrity_check: {integrity}")

# Switch default DB to stage3_trial.sqlite3
settings.DATABASES["default"]["NAME"] = str(stage3_db.resolve())

import requests
from crawler.items import EventItem
from crawler.parsers.sweep import parse_sweep_response
from crawler.pipelines import EventPipeline
from crawler.settings import USER_AGENT
from crawler.spiders.luma import _country_in_scope
from lumacrawl.models import Event, Host

# Record baseline counts
initial_total_hosts = Host.objects.count()
initial_calendar_hosts = Host.objects.filter(kind=Host.KIND_CALENDAR).count()
initial_user_hosts = Host.objects.filter(kind=Host.KIND_USER).count()
initial_events = Event.objects.count()

print(f"Baseline Counts: Total Hosts={initial_total_hosts} (Calendars={initial_calendar_hosts}, Users={initial_user_hosts}), Events={initial_events}")
print(f"User-Agent: {USER_AGENT}")

expected_email = "farhankhan.code@gmail.com"
assert expected_email in USER_AGENT, f"User-Agent missing {expected_email}: {USER_AGENT}"

# Seed queue: incomplete calendars first
incomplete_calendars = list(
    Host.objects.filter(kind=Host.KIND_CALENDAR, past_events_complete=False)
    .order_by("id")
    .values("luma_id", "slug", "name")
)
print(f"Found {len(incomplete_calendars)} incomplete calendars in baseline database.")

# Target queue structure: list of dicts
# {
#   "kind": "calendar" | "profile",
#   "api_id": str,
#   "slug": str,
#   "depth": int,
#   "cursor": str | None,
#   "page": int,
#   "cursor_resets": int,
# }
queue = []
queued_or_visited = set()

for cal in incomplete_calendars:
    api_id = cal["luma_id"]
    queue.append({
        "kind": "calendar",
        "api_id": api_id,
        "slug": cal["slug"] or api_id,
        "depth": 0,
        "cursor": None,
        "page": 1,
        "cursor_resets": 0,
    })
    queued_or_visited.add(api_id)

print(f"Seeded {len(queue)} calendars at depth 0 into the crawl queue.")

CHALLENGE_PATTERNS = [
    b"cf-browser-verification",
    b"challenge-running",
    b"turnstile",
    b"just a moment...",
    b"ddos-guard",
    b"security check",
    b"captcha",
]

KNOWN_ENTRY_KEYS = {
    "api_id", "event", "calendar", "hosts", "ticket_info", "cover_image",
    "registration_availability", "featured_guests", "manager_info", "guest_info",
    "host_info", "waitlist_active", "featured_city", "calendar_api_id", "is_manager",
    "platform", "status", "submitted_by_user_api_id", "tags", "guest_count", "ticket_count",
    "start_at",  # Cataloged in Stage 2
}

KNOWN_EVENT_KEYS = {
    "api_id", "calendar_api_id", "cover_url", "end_at", "event_type", "hide_rsvp",
    "location_type", "name", "one_to_one", "recurrence_id", "show_guest_list",
    "social_image_url", "start_at", "timezone", "url", "user_api_id", "visibility",
    "virtual_info", "geo_address_info", "geo_address_visibility", "coordinate",
    "waitlist_enabled", "waitlist_status", "meeting_url", "zoom_meeting_url",
    "duration_interval", "geo_address_json", "host",  # Cataloged in Stage 2
}

HARD_CAP_REQUESTS = 200
MAX_DEPTH = 2
MIN_DELAY_SECONDS = 5.0  # 0.2 RPS peak rate ceiling
SNOWBALL_COUNTRIES = ["IN"]

event_pipeline = EventPipeline()
requests_log = []
unexpected_fields = set()
consecutive_400 = 0
stopped_reason = ""
t_trial_start = time.perf_counter()

session = requests.Session()
session.headers.update({
    "User-Agent": USER_AGENT,
    "Accept": "application/json, text/plain, */*",
})


def matches_snowball_filter(event_dict):
    """Check if event is in India scope for relation following."""
    c = (event_dict.get("country") or "").strip()
    r = (event_dict.get("region") or "").strip()
    city = (event_dict.get("city") or "").strip()
    if c:
        return _country_in_scope(c, SNOWBALL_COUNTRIES)
    loc_text = f"{r} {city}".strip().casefold()
    if not loc_text:
        return False
    return any(_country_in_scope(tok, SNOWBALL_COUNTRIES) for tok in loc_text.split())


def pop_next_target():
    """Calendars first pop selection:
    1. Calendar continuation pages (page > 1)
    2. Calendars (page 1)
    3. User profiles
    """
    # 1. Active calendar continuation
    for i, t in enumerate(queue):
        if t["kind"] == "calendar" and t["page"] > 1:
            return queue.pop(i)
    # 2. Any calendar
    for i, t in enumerate(queue):
        if t["kind"] == "calendar":
            return queue.pop(i)
    # 3. Any profile continuation
    for i, t in enumerate(queue):
        if t["kind"] == "profile" and t["page"] > 1:
            return queue.pop(i)
    # 4. Any profile
    if queue:
        return queue.pop(0)
    return None


print("\nStarting Stage 3 crawl loop...")

while queue and len(requests_log) < HARD_CAP_REQUESTS:
    target = pop_next_target()
    if not target:
        break

    kind = target["kind"]
    api_id = target["api_id"]
    slug = target["slug"]
    depth = target["depth"]
    cursor = target["cursor"]
    page = target["page"]

    # Build URL
    if kind == "calendar":
        base_url = f"https://api.luma.com/calendar/get-items?calendar_api_id={api_id}&period=past"
    else:
        base_url = f"https://api.luma.com/user/profile/events-hosting?user_api_id={api_id}&period=past"

    url = f"{base_url}&pagination_cursor={cursor}" if cursor else base_url

    # Rate limiting delay
    if requests_log:
        time.sleep(MIN_DELAY_SECONDS)

    req_num = len(requests_log) + 1
    t_req_start = time.perf_counter()

    try:
        resp = session.get(url, timeout=15)
        latency_ms = (time.perf_counter() - t_req_start) * 1000.0
    except Exception as exc:
        stopped_reason = f"Network exception on request #{req_num}: {exc}"
        print(f"\n[STOP] {stopped_reason}")
        requests_log.append({
            "req_num": req_num,
            "target": slug,
            "kind": kind,
            "api_id": api_id,
            "page": page,
            "url": url,
            "status_code": 0,
            "latency_ms": round((time.perf_counter() - t_req_start) * 1000.0, 2),
            "events_returned": 0,
            "new_events": 0,
            "known_events": 0,
            "has_more": False,
            "next_cursor": None,
            "error": str(exc),
        })
        break

    status_code = resp.status_code

    req_entry = {
        "req_num": req_num,
        "target": slug,
        "kind": kind,
        "api_id": api_id,
        "page": page,
        "url": url,
        "status_code": status_code,
        "latency_ms": round(latency_ms, 2),
        "events_returned": 0,
        "new_events": 0,
        "known_events": 0,
        "has_more": False,
        "next_cursor": None,
    }
    requests_log.append(req_entry)

    # 1. Check HTTP Status Codes
    if status_code in (429, 403):
        stopped_reason = f"Received HTTP {status_code} on request #{req_num} ({url}). Circuit breaker tripped."
        print(f"\n[STOP] {stopped_reason}")
        break

    if status_code == 400:
        consecutive_400 += 1
        if target["cursor_resets"] == 0 and cursor:
            print(f"HTTP 400 with saved cursor for {slug}; resetting cursor and retrying once.")
            target["cursor"] = None
            target["cursor_resets"] = 1
            queue.insert(0, target)
        else:
            print(f"Repeated HTTP 400 for {slug} or target without cursor; marking failed.")
        if consecutive_400 >= 3:
            stopped_reason = f"Tripped repeated-400 circuit breaker ({consecutive_400} consecutive 400s). Stopping."
            print(f"\n[STOP] {stopped_reason}")
            break
        continue
    else:
        consecutive_400 = 0

    if status_code != 200:
        stopped_reason = f"Unexpected HTTP status {status_code} on request #{req_num} ({url}). Stopping."
        print(f"\n[STOP] {stopped_reason}")
        break

    # 2. Challenge & Anti-Bot Detection
    content_type = resp.headers.get("Content-Type", "").lower()
    is_json_content = "application/json" in content_type

    if not is_json_content:
        content_lower = resp.content.lower()
        for pattern in CHALLENGE_PATTERNS:
            if pattern in content_lower:
                stopped_reason = f"Detected anti-bot / challenge pattern {pattern.decode()} in non-JSON response #{req_num}. Stopping."
                print(f"\n[STOP] {stopped_reason}")
                break
        if not stopped_reason:
            stopped_reason = f"Non-JSON content type ({content_type}) on request #{req_num}. Stopping."
            print(f"\n[STOP] {stopped_reason}")
        break

    # 3. JSON Validation & Root Error / Challenge Detection
    try:
        data = resp.json()
    except Exception as exc:
        stopped_reason = f"Non-JSON response on request #{req_num} ({url}): {exc}. Stopping."
        print(f"\n[STOP] {stopped_reason}")
        break

    if isinstance(data, dict):
        if data.get("error") in ("challenge_required", "blocked", "captcha_required"):
            stopped_reason = f"JSON challenge error '{data.get('error')}' on request #{req_num}. Stopping."
            print(f"\n[STOP] {stopped_reason}")
            break

    # 4. Unexpected schema field detection
    if isinstance(data, dict):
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

    # 5. Parse sweep response
    try:
        route = "calendar" if kind == "calendar" else "profile"
        parsed_result = parse_sweep_response(data, route, is_backfilled=True)
    except Exception as exc:
        stopped_reason = f"Parser failure on {url}: {exc}. Stopping trial."
        print(f"\n[STOP] {stopped_reason}")
        break

    events = parsed_result.get("events", [])
    has_more = parsed_result.get("has_more", False)
    next_cursor = parsed_result.get("next_cursor")

    req_entry["events_returned"] = len(events)
    req_entry["has_more"] = has_more
    req_entry["next_cursor"] = next_cursor

    # 6. Ingest events into sandbox DB
    p_new = 0
    p_known = 0
    now = timezone.now()

    for ev in events:
        luma_id = ev.get("luma_id")
        if not luma_id:
            continue
        exists = Event.objects.filter(luma_id=luma_id).exists()
        if exists:
            p_known += 1
        else:
            p_new += 1

        item = EventItem()
        for f in EventItem.fields:
            if f in ev:
                item[f] = ev[f]
        item["is_backfilled"] = True
        event_pipeline.process_item(item, None)

    req_entry["new_events"] = p_new
    req_entry["known_events"] = p_known

    # 7. Pagination management
    if has_more and next_cursor:
        # Enqueue next page at SAME depth
        queue.insert(0, {
            "kind": kind,
            "api_id": api_id,
            "slug": slug,
            "depth": depth,
            "cursor": next_cursor,
            "page": page + 1,
            "cursor_resets": target["cursor_resets"],
        })
    else:
        # Sweep complete for this target
        if kind == "calendar":
            Host.objects.filter(luma_id=api_id).update(
                past_events_complete=True,
                calendar_swept_at=now,
            )
        else:
            Host.objects.filter(luma_id=api_id).update(
                past_events_complete=True,
                profile_swept_at=now,
            )

    # 8. Snowball following (with India country filter, up to depth 2)
    snowball_enqueued_hosts = 0
    snowball_enqueued_cals = 0

    if depth < MAX_DEPTH:
        for ev in events:
            # Check snowball filter
            if not matches_snowball_filter(ev):
                continue

            # Follow co-hosts
            for host_ref in ev.get("hosts", []):
                h_id = host_ref.get("luma_id")
                h_slug = host_ref.get("slug") or h_id
                if not h_id or h_id in queued_or_visited:
                    continue
                queued_or_visited.add(h_id)

                # Tombstone check
                if Host.objects.filter(luma_id=h_id, excluded=True).exists():
                    continue
                # Skip already complete hosts
                if Host.objects.filter(luma_id=h_id, past_events_complete=True).exists():
                    continue

                queue.append({
                    "kind": "profile",
                    "api_id": h_id,
                    "slug": h_slug,
                    "depth": depth + 1,
                    "cursor": None,
                    "page": 1,
                    "cursor_resets": 0,
                })
                snowball_enqueued_hosts += 1

            # Follow calendar relations
            cal_id = ev.get("calendar_luma_id") or (ev.get("calendar") or {}).get("api_id")
            cal_slug = (ev.get("calendar") or {}).get("slug") or cal_id
            if cal_id and cal_id not in queued_or_visited:
                queued_or_visited.add(cal_id)
                if not Host.objects.filter(luma_id=cal_id, excluded=True).exists():
                    if not Host.objects.filter(luma_id=cal_id, past_events_complete=True).exists():
                        queue.append({
                            "kind": "calendar",
                            "api_id": cal_id,
                            "slug": cal_slug,
                            "depth": depth + 1,
                            "cursor": None,
                            "page": 1,
                            "cursor_resets": 0,
                        })
                        snowball_enqueued_cals += 1

    # Log request progress
    cursor_display = (next_cursor[:18] + "...") if next_cursor else "None"
    print(
        f"[Req #{req_num:03d}/{HARD_CAP_REQUESTS}] [d={depth}] [{kind:8s}] {slug[:22]:22s} (p{page}) "
        f"-> {status_code} ({latency_ms:5.1f}ms) | {len(events):3d} ev ({p_new:2d} new, {p_known:2d} kn) "
        f"| more={str(has_more):5s} cur={cursor_display} | +sb({snowball_enqueued_hosts}u, {snowball_enqueued_cals}c) | q={len(queue)}"
    )

if not stopped_reason:
    if len(requests_log) >= HARD_CAP_REQUESTS:
        stopped_reason = f"Hit hard cap of {HARD_CAP_REQUESTS} requests."
    elif not queue:
        stopped_reason = "Frontier queue exhausted normally."

total_duration = time.perf_counter() - t_trial_start

# Compute final counts and growth
final_total_hosts = Host.objects.count()
final_calendar_hosts = Host.objects.filter(kind=Host.KIND_CALENDAR).count()
final_user_hosts = Host.objects.filter(kind=Host.KIND_USER).count()
final_events = Event.objects.count()

growth_hosts = final_total_hosts - initial_total_hosts
growth_cals = final_calendar_hosts - initial_calendar_hosts
growth_users = final_user_hosts - initial_user_hosts
growth_events = final_events - initial_events

total_returned = sum(r["events_returned"] for r in requests_log)
total_new = sum(r["new_events"] for r in requests_log)
total_known = sum(r["known_events"] for r in requests_log)

latencies = [r["latency_ms"] for r in requests_log if r["latency_ms"] > 0]
avg_latency = round(sum(latencies) / len(latencies), 2) if latencies else 0
min_latency = round(min(latencies), 2) if latencies else 0
max_latency = round(max(latencies), 2) if latencies else 0

print("\n" + "=" * 60)
print("=== STAGE 3 TRIAL EXECUTION COMPLETE ===")
print("=" * 60)
print(f"Total Requests: {len(requests_log)} / {HARD_CAP_REQUESTS}")
print(f"Duration: {total_duration:.2f} seconds (~{len(requests_log)/total_duration:.2f} RPS)")
print(f"Stop Reason: {stopped_reason}")
print(f"Latency: Avg {avg_latency} ms | Min {min_latency} ms | Max {max_latency} ms")
print(f"Events Harvested: {total_returned} returned ({total_new} new, {total_known} deduplicated)")
print(f"Host Growth:   {initial_total_hosts} -> {final_total_hosts} (+{growth_hosts}) [Calendars: +{growth_cals}, Users: +{growth_users}]")
print(f"Event Growth:  {initial_events} -> {final_events} (+{growth_events})")
print(f"Unexpected Fields Found: {len(unexpected_fields)}: {sorted(list(unexpected_fields))}")

# Save JSON report artifact
report_payload = {
    "trial_summary": {
        "stage": 3,
        "user_agent": USER_AGENT,
        "database": str(stage3_db.resolve()),
        "total_requests": len(requests_log),
        "hard_cap": HARD_CAP_REQUESTS,
        "max_depth": MAX_DEPTH,
        "snowball_countries": SNOWBALL_COUNTRIES,
        "stopped_reason": stopped_reason,
        "trial_duration_seconds": round(total_duration, 2),
        "avg_latency_ms": avg_latency,
        "min_latency_ms": min_latency,
        "max_latency_ms": max_latency,
        "baseline_counts": {
            "total_hosts": initial_total_hosts,
            "calendar_hosts": initial_calendar_hosts,
            "user_hosts": initial_user_hosts,
            "events": initial_events,
        },
        "final_counts": {
            "total_hosts": final_total_hosts,
            "calendar_hosts": final_calendar_hosts,
            "user_hosts": final_user_hosts,
            "events": final_events,
        },
        "growth": {
            "hosts_delta": growth_hosts,
            "calendars_delta": growth_cals,
            "users_delta": growth_users,
            "events_delta": growth_events,
        },
        "total_events_returned": total_returned,
        "new_events_found": total_new,
        "already_known_events": total_known,
        "unexpected_fields_count": len(unexpected_fields),
        "unexpected_fields": sorted(list(unexpected_fields)),
    },
    "requests": requests_log,
}

report_path = repo_root / "docs" / "stage3-trial-report.json"
with open(report_path, "w", encoding="utf-8") as f:
    json.dump(report_payload, f, indent=2)

print(f"\nReport saved to: {report_path}")
