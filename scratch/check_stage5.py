import sqlite3

conn = sqlite3.connect('scratch/stage5_trial.sqlite3')
conn.row_factory = sqlite3.Row

print('--- PENDING TARGETS BY KIND AND DEPTH ---')
for row in conn.execute("SELECT kind, depth, count(*) as count FROM lumacrawl_crawltarget WHERE status = 'pending' GROUP BY kind, depth ORDER BY kind, depth"):
    print(f"Kind: {row['kind']}, Depth: {row['depth']}, Count: {row['count']}")

total_pending = conn.execute("SELECT count(*) as count FROM lumacrawl_crawltarget WHERE status = 'pending'").fetchone()['count']
print(f"Total Pending: {total_pending}")

print('\n--- ALL TARGETS BY STATUS ---')
for row in conn.execute("SELECT status, count(*) as count FROM lumacrawl_crawltarget GROUP BY status"):
    print(f"Status: {row['status']}, Count: {row['count']}")

print('\n--- HOST STATS ---')
host_count = conn.execute("SELECT count(*) as count FROM lumacrawl_host").fetchone()['count']
swept_hosts = conn.execute("SELECT count(*) as count FROM lumacrawl_host WHERE past_events_complete = 1").fetchone()['count']
print(f"Total Hosts: {host_count}, Swept Hosts: {swept_hosts}")

print('\n--- EVENT STATS ---')
event_count = conn.execute("SELECT count(*) as count FROM lumacrawl_event").fetchone()['count']
backfilled = conn.execute("SELECT count(*) as count FROM lumacrawl_event WHERE is_backfilled = 1").fetchone()['count']
print(f"Total Events: {event_count}, Backfilled Events: {backfilled}")
conn.close()
