import datetime
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

db_file = Path("db.sqlite3")
assert db_file.exists(), f"Database {db_file} does not exist!"

# 1. Take Pre-Migration Backup
timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
backup_dir = Path("C:/Users/farha/Documents/LumaCrawlerBackups")
backup_dir.mkdir(parents=True, exist_ok=True)
backup_file = backup_dir / f"luma_crawler_{timestamp}_pre_migration0019.sqlite3"

print(f"Creating pre-migration backup to {backup_file} ...")
shutil.copy2(db_file, backup_file)

# Compute SHA-256 of backup
sha256 = hashlib.sha256()
with open(backup_file, "rb") as f:
    while chunk := f.read(1024 * 1024):
        sha256.update(chunk)
backup_sha256 = sha256.hexdigest()
backup_size = backup_file.stat().st_size
print(f"Backup SHA-256: {backup_sha256}")
print(f"Backup Size: {backup_size} bytes ({backup_size / (1024**2):.1f} MB)")

# Check row counts before
conn = sqlite3.connect(str(db_file))
conn.row_factory = sqlite3.Row
integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
assert integrity == "ok", f"Integrity check failed: {integrity}"
events_before = conn.execute("SELECT count(*) FROM lumacrawl_event").fetchone()[0]
hosts_before = conn.execute("SELECT count(*) FROM lumacrawl_host").fetchone()[0]
conn.close()
print(f"Pre-migration baseline: {events_before} events, {hosts_before} hosts")

# 2. Apply migration 0019
print("Applying migration 0019...")
res = subprocess.run([sys.executable, "manage.py", "migrate", "lumacrawl", "0019"], capture_output=True, text=True)
print("Migrate stdout:\n", res.stdout)
if res.returncode != 0:
    print("Migrate stderr:\n", res.stderr)
    sys.exit(res.returncode)

# 3. Flag stored online events failing the strict rule
sys.path.insert(0, str(Path(".").resolve()))
import django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.db import models
from lumacrawl.models import Event

# Strict rule: keep only if event's own timezone is Asia/Kolkata or Asia/Calcutta
# Online events: country is empty or null
online_events_failing = Event.objects.filter(
    models.Q(country="") | models.Q(country__isnull=True)
).exclude(
    timezone__iexact="Asia/Kolkata"
).exclude(
    timezone__iexact="Asia/Calcutta"
)

count_failing = online_events_failing.count()
print(f"Total online events failing strict rule: {count_failing}")

# Flag them
updated = online_events_failing.update(is_out_of_scope=True)
print(f"Successfully flagged {updated} stored online events with is_out_of_scope=True")

# Verify sample of flagged events (including AI Dayton, Rote Playoffs, Mergetober)
for luma_id in ["evt-lcQ2mUBLaBRYtTl", "evt-KqAhAAZ2UNnHQgw", "evt-iq7tKBoTd1y6i6u", "evt-WCzuOncVk881lOR", "evt-0jv6sKB7GcllNza"]:
    e = Event.objects.filter(luma_id=luma_id).first()
    if e:
        print(f"  {e.luma_id}: {e.name[:45]} | tz={e.timezone} | is_out_of_scope={e.is_out_of_scope}")

# Total events verification
total_events = Event.objects.count()
flagged_events = Event.objects.filter(is_out_of_scope=True).count()
in_scope_events = Event.objects.filter(is_out_of_scope=False).count()
print(f"\nFinal Event Counts:")
print(f"  Total events: {total_events} (no data deleted: {total_events == events_before})")
print(f"  Flagged out-of-scope: {flagged_events}")
print(f"  In-scope: {in_scope_events}")
