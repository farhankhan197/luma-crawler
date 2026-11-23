import sqlite3
c = sqlite3.connect("db.sqlite3")
e = c.execute("SELECT id, luma_id, name, calendar_id FROM lumacrawl_event WHERE luma_id='evt-0jv6sKB7GcllNza'").fetchone()
print("Event:", e)
if e and e[3]:
    cal = c.execute("SELECT id, luma_id, kind, name, timezone, raw_json FROM lumacrawl_host WHERE id=?", (e[3],)).fetchone()
    print("Calendar:", cal[:5])
    print("raw_json:", cal[5][:200] if cal[5] else None)
c.close()
