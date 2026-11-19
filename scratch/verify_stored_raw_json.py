"""scratch/verify_stored_raw_json.py

Read-only verification of Stage 1 parsers against all real stored raw_json in db.sqlite3.
"""
import os
import sys
import time
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django
django.setup()

from crawler.parsers.event import parse_event
from crawler.parsers.host import parse_host, parse_calendar
from crawler.parsers.sweep import parse_list_entry
from lumacrawl.models import Event, Host

print("=== Running Stage 1 Parsers against Stored raw_json (Read-Only) ===")

# 1. Event parser check
t0 = time.perf_counter()
events = Event.objects.exclude(raw_json={}).only("id", "luma_id", "raw_json")
total_events = events.count()
event_parse_errors = []
event_success = 0

for ev in events.iterator(chunk_size=500):
    try:
        parsed = parse_event({}, api_data=ev.raw_json)
        if not parsed.get("luma_id"):
            event_parse_errors.append((ev.luma_id, "Missing parsed luma_id"))
        else:
            event_success += 1
    except Exception as exc:
        event_parse_errors.append((ev.luma_id, f"Exception: {exc}"))

elapsed_events = time.perf_counter() - t0
print(f"Events: {event_success}/{total_events} parsed cleanly in {elapsed_events:.2f}s (Errors: {len(event_parse_errors)})")

# 2. List entry parser check (simulating calendar/profile sweep entry against stored event shapes)
t0 = time.perf_counter()
sweep_success = 0
sweep_errors = []
for ev in events.iterator(chunk_size=500):
    try:
        # Wrap stored event as a sweep list entry
        entry = {"event": ev.raw_json}
        parsed = parse_list_entry(entry, "calendar", is_backfilled=True)
        if not parsed or not parsed.get("luma_id"):
            sweep_errors.append((ev.luma_id, "Missing parsed luma_id from sweep entry"))
        else:
            sweep_success += 1
    except Exception as exc:
        sweep_errors.append((ev.luma_id, f"Exception: {exc}"))

elapsed_sweep = time.perf_counter() - t0
print(f"Sweep Entries: {sweep_success}/{total_events} parsed cleanly in {elapsed_sweep:.2f}s (Errors: {len(sweep_errors)})")

# 3. User host profile parser check
t0 = time.perf_counter()
user_hosts = Host.objects.filter(kind="user").exclude(raw_json={}).only("id", "luma_id", "raw_json")
total_users = user_hosts.count()
user_success = 0
user_errors = []

for u in user_hosts.iterator(chunk_size=500):
    try:
        parsed = parse_host({}, api_data=u.raw_json)
        if not parsed.get("luma_id"):
            user_errors.append((u.luma_id, "Missing parsed luma_id"))
        else:
            user_success += 1
    except Exception as exc:
        user_errors.append((u.luma_id, f"Exception: {exc}"))

elapsed_users = time.perf_counter() - t0
print(f"User Profiles: {user_success}/{total_users} parsed cleanly in {elapsed_users:.2f}s (Errors: {len(user_errors)})")

# 4. Calendar profile parser check
t0 = time.perf_counter()
cal_hosts = Host.objects.filter(kind="calendar").exclude(raw_json={}).only("id", "luma_id", "raw_json")
total_cals = cal_hosts.count()
cal_success = 0
cal_errors = []

for c in cal_hosts.iterator(chunk_size=100):
    try:
        parsed = parse_calendar({}, api_data=c.raw_json)
        if not parsed.get("luma_id"):
            cal_errors.append((c.luma_id, "Missing parsed luma_id"))
        else:
            cal_success += 1
    except Exception as exc:
        cal_errors.append((c.luma_id, f"Exception: {exc}"))

elapsed_cals = time.perf_counter() - t0
print(f"Calendars: {cal_success}/{total_cals} parsed cleanly in {elapsed_cals:.2f}s (Errors: {len(cal_errors)})")

print("\n=== Summary ===")
total_all = total_events + total_events + total_users + total_cals
total_errors = len(event_parse_errors) + len(sweep_errors) + len(user_errors) + len(cal_errors)
print(f"Total Records Tested: {total_all}")
print(f"Total Parse Errors: {total_errors}")

if total_errors > 0:
    print("\nSample Errors:")
    for err in (event_parse_errors + sweep_errors + user_errors + cal_errors)[:10]:
        print(f"  ID={err[0]}: {err[1]}")
    sys.exit(1)
else:
    print("ALL STORED RECORDS PARSED CLEANLY WITH ZERO ERRORS.")
    sys.exit(0)
