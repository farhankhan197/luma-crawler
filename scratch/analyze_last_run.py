import json
import re
import sqlite3

# 1. Dropped events
with open("docs/live_backfill_300.log", "r", encoding="utf-8") as f:
    log_text = f.read()

dropped_scope_lines = [line for line in log_text.splitlines() if "outside scope IN" in line]
print(f"Total events explicitly dropped by scope filter in log: {len(dropped_scope_lines)}")

# Look at total events returned vs saved
total_events_returned = 0
for m in re.finditer(r"\[SWEEP_REQ\].*?events=(\d+)", log_text):
    total_events_returned += int(m.group(1))

print(f"Total event entries returned across 300 sweep pages: {total_events_returned}")

# 2. Which calendar took 62 pages?
with open("scratch/live_backfill_300_report.json", "r", encoding="utf-8") as f:
    report = json.load(f)

cal_62 = None
for cid, cnt in report.get("requests_per_calendar", {}).items():
    if cnt == 62:
        cal_62 = cid

print(f"\nCalendar ID that took 62 pages: {cal_62}")

conn = sqlite3.connect("db.sqlite3")
conn.row_factory = sqlite3.Row
if cal_62:
    row = conn.execute("SELECT * FROM lumacrawl_host WHERE luma_id = ?", (cal_62,)).fetchone()
    if row:
        print(f"  Name: {row['name']}")
        print(f"  Slug: {row['slug']}")
        print(f"  Kind: {row['kind']}")
        print(f"  Timezone: {row['timezone']}")
        print(f"  Bio: {row['bio'][:100] if row['bio'] else ''}")
        print(f"  Website: {row['website']}")
        print(f"  Past events complete: {bool(row['past_events_complete'])}")

# 3. Sample of 30 online events kept under IN
# Events in lumacrawl_event created recently with empty country
online_rows = conn.execute("""
    SELECT e.luma_id, e.name, e.city, e.country, e.location_type, e.start_at, e.timezone, h.name as cal_name, h.luma_id as cal_id
    FROM lumacrawl_event e
    LEFT JOIN lumacrawl_host h ON e.calendar_id = h.id
    WHERE (e.country IS NULL OR e.country = '')
    ORDER BY e.id DESC
    LIMIT 30
""").fetchall()

print(f"\nSample of 30 online events kept under IN:")
for i, r in enumerate(online_rows, 1):
    c_name = r["cal_name"] or r["cal_id"] or "Unknown"
    print(f"{i:2d}. [{r['luma_id']}] \"{r['name'][:40]}\" | Calendar: {c_name} | City: '{r['city']}' | LocType: '{r['location_type']}' | Timezone: '{r['timezone']}'")

conn.close()
