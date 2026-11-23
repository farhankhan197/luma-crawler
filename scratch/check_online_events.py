import sqlite3

c = sqlite3.connect("db.sqlite3")
total = c.execute("SELECT count(*) FROM lumacrawl_event").fetchone()[0]
in_cnt = c.execute("SELECT count(*) FROM lumacrawl_event WHERE country = 'IN'").fetchone()[0]
empty_cnt = c.execute("SELECT count(*) FROM lumacrawl_event WHERE country = '' OR country IS NULL").fetchone()[0]
other_cnt = c.execute("SELECT count(*) FROM lumacrawl_event WHERE country != 'IN' AND country != '' AND country IS NOT NULL").fetchone()[0]
print(f"Total: {total}, IN: {in_cnt}, Empty country (online): {empty_cnt}, Other country: {other_cnt}")

other = c.execute("SELECT id, luma_id, name, country, timezone FROM lumacrawl_event WHERE country != 'IN' AND country != '' AND country IS NOT NULL").fetchall()
print(f"\nOther country events ({len(other)}):")
for r in other:
    print(" ", r)

pass_strict = c.execute("SELECT count(*) FROM lumacrawl_event WHERE (country = '' OR country IS NULL) AND LOWER(TRIM(timezone)) IN ('asia/kolkata', 'asia/calcutta')").fetchone()[0]
fail_strict = c.execute("SELECT count(*) FROM lumacrawl_event WHERE (country = '' OR country IS NULL) AND LOWER(TRIM(timezone)) NOT IN ('asia/kolkata', 'asia/calcutta')").fetchone()[0]
print(f"\nPass strict (Asia/Kolkata or Asia/Calcutta): {pass_strict}")
print(f"Fail strict (other timezones): {fail_strict}")

c.close()
