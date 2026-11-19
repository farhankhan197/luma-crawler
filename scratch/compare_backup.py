import sqlite3

backup = "C:/Users/farha/Documents/LumaCrawlerBackups/luma_crawler_20261119T100802Z_pre_live_db.sqlite3"
c1 = sqlite3.connect("db.sqlite3")
c2 = sqlite3.connect(backup)

tables1 = sorted([r[0] for r in c1.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()])
tables2 = sorted([r[0] for r in c2.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()])

diffs = []
for t in sorted(set(tables1 + tables2)):
    cnt1 = c1.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
    cnt2 = c2.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
    if cnt1 != cnt2:
        diffs.append((t, cnt1, cnt2))

print(f"Row count differences across all {len(tables1)} tables: {diffs}")
print(f"Schema matches: {tables1 == tables2}")
c1.close()
c2.close()
