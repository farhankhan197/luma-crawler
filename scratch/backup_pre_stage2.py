"""scratch/backup_pre_stage2.py
Online SQLite backup of db.sqlite3 before Stage 2 trial.
"""
import datetime
import hashlib
import os
import sqlite3

now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
backup_dir = r"C:\Users\farha\Documents\LumaCrawlerBackups"
os.makedirs(backup_dir, exist_ok=True)
backup_path = os.path.join(backup_dir, f"luma_crawler_{now_iso}_pre_stage2_trial.sqlite3")

src = sqlite3.connect("db.sqlite3")
dst = sqlite3.connect(backup_path)
src.backup(dst)
dst.close()
src.close()

chk = sqlite3.connect(backup_path)
integrity = chk.execute("PRAGMA integrity_check").fetchone()[0]
chk.close()

size = os.path.getsize(backup_path)

h = hashlib.sha256()
with open(backup_path, "rb") as f:
    while chunk := f.read(65536):
        h.update(chunk)

print(f"BACKUP_PATH={backup_path}")
print(f"SIZE_BYTES={size}")
print(f"INTEGRITY={integrity}")
print(f"SHA256={h.hexdigest()}")
