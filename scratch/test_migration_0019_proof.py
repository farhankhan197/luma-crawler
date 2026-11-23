import os
import shutil
import sqlite3
from pathlib import Path
import sys

scratch_dir = Path("scratch")
scratch_dir.mkdir(exist_ok=True)
scratch_db = scratch_dir / "migration_0019_proof.sqlite3"
if scratch_db.exists():
    scratch_db.unlink()

print("1. Creating scratch copy from live db.sqlite3...")
src_conn = sqlite3.connect("db.sqlite3")
dst_conn = sqlite3.connect(scratch_db)
src_conn.backup(dst_conn)
src_conn.close()
dst_conn.close()

# Configure Django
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

counts_initial = get_row_counts()
cols_initial = get_columns("lumacrawl_event")
print(f"Initial State (at migration 0019): {counts_initial}")
print(f"'is_out_of_scope' in lumacrawl_event: {'is_out_of_scope' in cols_initial}")
assert "is_out_of_scope" in cols_initial, "Expected is_out_of_scope to be in initial columns"

# Step 1: Migrate Reverse back to 0018
print("\n--- STEP 1: MIGRATE REVERSE BACK TO 0018 ---")
call_command("migrate", "lumacrawl", "0018", verbosity=1)
counts_0018 = get_row_counts()
cols_0018 = get_columns("lumacrawl_event")
print(f"After Migrate Reverse to 0018: {counts_0018}")
print(f"'is_out_of_scope' in lumacrawl_event: {'is_out_of_scope' in cols_0018}")
assert "is_out_of_scope" not in cols_0018, "is_out_of_scope should have been removed"
assert counts_0018 == counts_initial, f"Row counts must be identical! Got {counts_0018} vs {counts_initial}"

# Step 2: Migrate Forward to 0019
print("\n--- STEP 2: MIGRATE FORWARD TO 0019 ---")
call_command("migrate", "lumacrawl", "0019", verbosity=1)
counts_0019 = get_row_counts()
cols_0019 = get_columns("lumacrawl_event")
print(f"After Migrate Forward to 0019: {counts_0019}")
print(f"'is_out_of_scope' in lumacrawl_event: {'is_out_of_scope' in cols_0019}")
assert "is_out_of_scope" in cols_0019, "is_out_of_scope should have been re-added"
assert counts_0019 == counts_initial, f"Row counts must be identical! Got {counts_0019} vs {counts_initial}"

print("\n--- INTEGRITY CHECK ---")
conn = sqlite3.connect(scratch_db)
integrity = conn.execute("PRAGMA integrity_check").fetchall()
conn.close()
print(f"PRAGMA integrity_check: {integrity}")
assert integrity == [("ok",)], "Integrity check failed!"

print("\nSUCCESS: Migration 0019 reverse and forward verified with 100% row preservation.")
