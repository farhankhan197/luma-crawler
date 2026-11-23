import sqlite3

c = sqlite3.connect("db.sqlite3")
print("PRAGMA integrity_check:", c.execute("PRAGMA integrity_check").fetchone()[0])

rows = c.execute("SELECT timezone, count(*) FROM lumacrawl_event WHERE id > 20792 AND (country = '' OR country IS NULL) GROUP BY timezone").fetchall()
print("Batch 3 online events timezones:")
for r in rows:
    print(" ", r)

out_of_scope_new = c.execute("SELECT count(*) FROM lumacrawl_event WHERE id > 20792 AND is_out_of_scope = 1").fetchone()[0]
print("New events with is_out_of_scope=1:", out_of_scope_new)

# Health metrics
cals_swept = c.execute("SELECT count(*) FROM lumacrawl_host WHERE kind='calendar' AND past_events_complete=1").fetchone()[0]
cals_pending = c.execute("SELECT count(*) FROM lumacrawl_crawltarget WHERE kind='calendar_history' AND status='pending'").fetchone()[0]
profs_pending = c.execute("SELECT count(*) FROM lumacrawl_crawltarget WHERE kind='profile_history' AND status='pending'").fetchone()[0]
in_prog = c.execute("SELECT count(*) FROM lumacrawl_crawltarget WHERE status='in_progress'").fetchone()[0]

print(f"\nHealth Page Metrics:")
print(f"  Calendars swept:   {cals_swept}")
print(f"  Calendars pending: {cals_pending}")
print(f"  Profiles pending:  {profs_pending}")
print(f"  In-progress:       {in_prog}")
est_reqs = int(cals_pending * 1.5 + profs_pending * 1.2)
print(f"  Estimated requests remaining: {est_reqs:,} (~{(est_reqs + 999)//1000} daily batches)")

c.close()
