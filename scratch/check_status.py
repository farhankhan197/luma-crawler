import sqlite3

c = sqlite3.connect("db.sqlite3")
print("PRAGMA integrity_check:", c.execute("PRAGMA integrity_check").fetchone()[0])
print("Total Hosts:", c.execute("SELECT count(*) FROM lumacrawl_host").fetchone()[0])
print("Total Events:", c.execute("SELECT count(*) FROM lumacrawl_event").fetchone()[0])
print("Total CrawlTargets:", c.execute("SELECT count(*) FROM lumacrawl_crawltarget").fetchone()[0])

runs = c.execute("SELECT id, status, active_slot, started_at, heartbeat_at, finished_at, process_id FROM lumacrawl_crawlrun ORDER BY id DESC LIMIT 3").fetchall()
print("\nRecent CrawlRuns:")
for r in runs:
    print(" ", r)

in_prog = c.execute("SELECT count(*) FROM lumacrawl_crawltarget WHERE status = 'in_progress'").fetchone()[0]
print("\nIn-progress targets:", in_prog)

cals_swept = c.execute("SELECT count(*) FROM lumacrawl_host WHERE kind='calendar' AND past_events_complete=1").fetchone()[0]
cals_pending = c.execute("SELECT count(*) FROM lumacrawl_crawltarget WHERE kind='calendar_history' AND status='pending'").fetchone()[0]
profs_pending = c.execute("SELECT count(*) FROM lumacrawl_crawltarget WHERE kind='profile_history' AND status='pending'").fetchone()[0]
print(f"Calendars swept: {cals_swept}")
print(f"Calendars pending: {cals_pending}")
print(f"Profiles pending: {profs_pending}")

# Check duplicate events
dups = c.execute("SELECT count(*) FROM (SELECT luma_id FROM lumacrawl_event GROUP BY luma_id HAVING count(*) > 1)").fetchone()[0]
print(f"Duplicate luma_ids: {dups}")

c.close()
