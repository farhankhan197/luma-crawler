import sqlite3

conn = sqlite3.connect('db.sqlite3')
conn.row_factory = sqlite3.Row

print('--- LIVE DB STATS ---')
hosts_total = conn.execute("SELECT count(*) as c FROM lumacrawl_host").fetchone()['c']
cals = conn.execute("SELECT count(*) as c FROM lumacrawl_host WHERE kind = 'calendar'").fetchone()['c']
profs = conn.execute("SELECT count(*) as c FROM lumacrawl_host WHERE kind != 'calendar'").fetchone()['c']
swept_legacy = conn.execute("SELECT count(*) as c FROM lumacrawl_host WHERE past_events_complete = 1").fetchone()['c']
print(f"Total Hosts: {hosts_total} (Calendars: {cals}, Profiles: {profs})")
print(f"Legacy Swept Hosts (to be re-swept once): {swept_legacy}")

print('\n--- TARGETS IN LIVE DB BY KIND AND STATUS ---')
for r in conn.execute("SELECT kind, status, count(*) as c FROM lumacrawl_crawltarget GROUP BY kind, status ORDER BY kind, status"):
    print(f"{r['kind']:<25} {r['status']:<12} {r['c']}")

total_pending = conn.execute("SELECT count(*) as c FROM lumacrawl_crawltarget WHERE status = 'pending'").fetchone()['c']
print(f"\nTotal Pending Targets: {total_pending:,}")
conn.close()
