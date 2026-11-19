import sqlite3
import time

for attempt in range(15):
    try:
        conn = sqlite3.connect("db.sqlite3", timeout=30.0)
        conn.execute("PRAGMA busy_timeout = 30000")
        conn.execute("UPDATE lumacrawl_crawlcontrol SET state = 'paused', pause_reason = 'Paused by operator: off network for a while.' WHERE id = 1")
        conn.execute("UPDATE lumacrawl_crawlrun SET status = 'paused' WHERE active_slot = 1")
        conn.commit()
        print("SUCCESS: Crawl state updated to PAUSED.")
        ctrl = conn.execute("SELECT state, pause_reason FROM lumacrawl_crawlcontrol WHERE id = 1").fetchone()
        run = conn.execute("SELECT id, status, active_slot FROM lumacrawl_crawlrun WHERE active_slot = 1").fetchone()
        print(f"CrawlControl: state={ctrl[0]}, reason={ctrl[1]}")
        if run:
            print(f"CrawlRun #{run[0]}: status={run[1]}, active_slot={run[2]}")
        conn.close()
        break
    except sqlite3.OperationalError as e:
        print(f"Attempt {attempt+1} busy, waiting... ({e})")
        time.sleep(1.5)
