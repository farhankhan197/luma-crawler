import os
import shutil
import sqlite3
from pathlib import Path

# Setup scratch test database from active db.sqlite3
scratch_dir = Path("scratch")
scratch_dir.mkdir(exist_ok=True)
scratch_db = scratch_dir / "migration_test.sqlite3"
if scratch_db.exists():
    scratch_db.unlink()

print("1. Creating scratch copy from live db.sqlite3...")
src_conn = sqlite3.connect("db.sqlite3")
dst_conn = sqlite3.connect(scratch_db)
src_conn.backup(dst_conn)
src_conn.close()
dst_conn.close()

# Configure Django to point to scratch_db
import sys
sys.path.insert(0, str(Path(".").resolve()))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django
django.setup()
from django.conf import settings
from django.core.management import call_command
from django.db import connection

connection.close()
settings.DATABASES["default"]["NAME"] = str(scratch_db)

def get_row_counts():
    conn = sqlite3.connect(scratch_db)
    counts = {
        "hosts": conn.execute("SELECT count(*) FROM lumacrawl_host").fetchone()[0],
        "events": conn.execute("SELECT count(*) FROM lumacrawl_event").fetchone()[0],
        "targets": conn.execute("SELECT count(*) FROM lumacrawl_crawltarget").fetchone()[0],
        "runs": conn.execute("SELECT count(*) FROM lumacrawl_crawlrun").fetchone()[0],
        "snapshots": conn.execute("SELECT count(*) FROM lumacrawl_eventsnapshot").fetchone()[0],
    }
    conn.close()
    return counts

def get_columns(table):
    conn = sqlite3.connect(scratch_db)
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
    conn.close()
    return cols

counts_0017_initial = get_row_counts()
print(f"Initial State (at migration 0017): {counts_0017_initial}")
assert "past_events_scope" not in get_columns("lumacrawl_host")
assert "scope" not in get_columns("lumacrawl_crawlrun")

# Step 1: Migrate Forward to 0018
print("\n--- STEP 1: MIGRATE FORWARD TO 0018 ---")
call_command("migrate", "lumacrawl", "0018_crawler_scope", verbosity=1)
counts_0018_fwd = get_row_counts()
print(f"After Migrate Forward to 0018: {counts_0018_fwd}")
assert "past_events_scope" in get_columns("lumacrawl_host")
assert "scope" in get_columns("lumacrawl_crawlrun")
assert counts_0018_fwd == counts_0017_initial, "Row counts must match after forward migration!"

# Step 2: Migrate Reverse back to 0017
print("\n--- STEP 2: MIGRATE REVERSE BACK TO 0017 ---")
call_command("migrate", "lumacrawl", "0017", verbosity=1)
counts_0017_rev = get_row_counts()
print(f"After Migrate Reverse to 0017: {counts_0017_rev}")
assert "past_events_scope" not in get_columns("lumacrawl_host")
assert "scope" not in get_columns("lumacrawl_crawlrun")
assert counts_0017_rev == counts_0017_initial, "Row counts must match after rollback migration!"

# Step 3: Migrate Forward again to 0018
print("\n--- STEP 3: MIGRATE FORWARD AGAIN TO 0018 ---")
call_command("migrate", "lumacrawl", "0018_crawler_scope", verbosity=1)
counts_0018_fwd2 = get_row_counts()
print(f"After Re-Migrate Forward to 0018: {counts_0018_fwd2}")
assert "past_events_scope" in get_columns("lumacrawl_host")
assert "scope" in get_columns("lumacrawl_crawlrun")
assert counts_0018_fwd2 == counts_0017_initial, "Row counts must match after second forward migration!"

print("\nSUCCESS: Forward -> Reverse -> Forward migration cycle verified with 100% row preservation.")
