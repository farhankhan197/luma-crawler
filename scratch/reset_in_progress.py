import sqlite3
c = sqlite3.connect("db.sqlite3")
count = c.execute("UPDATE lumacrawl_crawltarget SET status='pending' WHERE status='in_progress'").rowcount
c.commit()
print(f"Reset {count} in-progress targets to pending.")
c.close()
