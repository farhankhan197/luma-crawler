import psutil
import sqlite3
import time

conn = sqlite3.connect("db.sqlite3", timeout=30.0)
conn.execute("PRAGMA busy_timeout = 30000")

row = conn.execute("SELECT process_id FROM lumacrawl_crawlrun WHERE id = 25").fetchone()
pid = row[0] if row else None
print("Stopping crawler processes for run #25, PID:", pid)

if pid and psutil.pid_exists(pid):
    parent = psutil.Process(pid)
    children = parent.children(recursive=True)
    for c in children:
        print(f"Terminating child PID {c.pid} ({c.name()})...")
        try:
            c.terminate()
        except Exception as e:
            print(f"Child error: {e}")
    print(f"Terminating parent PID {pid} ({parent.name()})...")
    try:
        parent.terminate()
    except Exception as e:
        print(f"Parent error: {e}")

time.sleep(2)

# Verify killed or force kill if needed
if pid and psutil.pid_exists(pid):
    try:
        psutil.Process(pid).kill()
    except:
        pass

conn.execute("UPDATE lumacrawl_crawlcontrol SET state = 'paused', pause_reason = 'Paused by operator: off network for a while.' WHERE id = 1")
conn.execute("UPDATE lumacrawl_crawlrun SET status = 'paused', active_slot = NULL, finished_at = datetime('now') WHERE id = 25")
reset_count = conn.execute("UPDATE lumacrawl_crawltarget SET status = 'pending' WHERE status = 'in_progress'").rowcount
conn.commit()

print(f"SUCCESS: Crawl is completely paused.")
print(f"Reset {reset_count} in-progress targets back to pending (all cursors preserved).")

# Verify database state
ctrl = conn.execute("SELECT state, pause_reason FROM lumacrawl_crawlcontrol WHERE id = 1").fetchone()
run = conn.execute("SELECT id, status, active_slot FROM lumacrawl_crawlrun WHERE id = 25").fetchone()
print(f"CrawlControl: state={ctrl[0]}, reason={ctrl[1]}")
print(f"CrawlRun #25: status={run[1]}, active_slot={run[2]}")

# Targets with cursors preserved
cur_count = conn.execute("SELECT count(*) FROM lumacrawl_crawltarget WHERE cursor != '' AND status = 'pending'").fetchone()[0]
print(f"Pending targets with preserved cursors ready for resume: {cur_count}")

conn.close()
