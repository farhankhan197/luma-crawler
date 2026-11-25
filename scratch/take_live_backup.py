import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

source_path = Path("db.sqlite3").resolve()
timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
backup_dir = Path("C:/Users/farha/Documents/LumaCrawlerBackups")
backup_dir.mkdir(parents=True, exist_ok=True)
backup_file = backup_dir / f"luma_crawler_{timestamp}_pre_live_db.sqlite3"

print(f"Backing up {source_path} to {backup_file} via SQLite online backup API...")
src_conn = sqlite3.connect(source_path)
dst_conn = sqlite3.connect(backup_file)
with dst_conn:
    src_conn.backup(dst_conn, pages=250)
dst_conn.close()
src_conn.close()

# Verify integrity
chk_conn = sqlite3.connect(backup_file)
chk_conn.row_factory = sqlite3.Row
integrity = chk_conn.execute("PRAGMA integrity_check").fetchone()[0]
assert integrity == "ok", f"Integrity check failed: {integrity}"

# Row counts
tables = [
    r[0]
    for r in chk_conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
]

row_counts = {}
for table in tables:
    count = chk_conn.execute(f"SELECT count(*) as c FROM \"{table}\"").fetchone()["c"]
    row_counts[table] = count

chk_conn.close()

# Compute SHA-256
sha256 = hashlib.sha256()
with open(backup_file, "rb") as f:
    while chunk := f.read(1024 * 1024):
        sha256.update(chunk)
digest = sha256.hexdigest()
file_size = backup_file.stat().st_size

manifest = {
    "timestamp": timestamp,
    "source": str(source_path),
    "backup_path": str(backup_file),
    "file_size": file_size,
    "sha256": digest,
    "integrity_check": integrity,
    "row_counts": row_counts,
}

manifest_file = backup_dir / f"luma_crawler_{timestamp}_pre_live_db.manifest.json"
manifest_file.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

print(f"SUCCESS: Backup complete.")
print(f"Path: {backup_file}")
print(f"Size: {file_size:,} bytes")
print(f"SHA-256: {digest}")
print(f"Integrity: {integrity}")
print(f"Total tables: {len(row_counts)}")
for t, c in row_counts.items():
    if c > 0:
        print(f"  {t}: {c:,}")
