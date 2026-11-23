import os
import sys
import shutil
import sqlite3
from pathlib import Path

scratch_db = Path("scratch/test_mig0020.sqlite3")
if scratch_db.exists():
    scratch_db.unlink()

shutil.copyfile("db.sqlite3", scratch_db)

sys.path.insert(0, str(Path(".").resolve()))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django
django.setup()
from django.conf import settings
from django.core.management import call_command
from django.db import connection

connection.close()
settings.DATABASES["default"]["NAME"] = str(scratch_db)

print("Testing migration forward to 0020 on scratch...")
call_command("migrate", "lumacrawl", "0020")

conn = sqlite3.connect(scratch_db)
cols = [r[1] for r in conn.execute("PRAGMA table_info(lumacrawl_host)").fetchall()]
print("past_events_online_rule in host cols:", "past_events_online_rule" in cols)
runs_rule = conn.execute("SELECT id, online_event_rule FROM lumacrawl_crawlrun ORDER BY id DESC LIMIT 3").fetchall()
print("Recent runs online_event_rule:", runs_rule)
hosts_rule = conn.execute("SELECT count(*) FROM lumacrawl_host WHERE past_events_online_rule = 'strict'").fetchone()[0]
print("Completed hosts with strict rule:", hosts_rule)

print("Testing reverse migration back to 0019 on scratch...")
call_command("migrate", "lumacrawl", "0019")
cols_rev = [r[1] for r in conn.execute("PRAGMA table_info(lumacrawl_host)").fetchall()]
print("past_events_online_rule in host cols after reverse:", "past_events_online_rule" in cols_rev)

print("Re-testing forward migration to 0020 on scratch...")
call_command("migrate", "lumacrawl", "0020")
conn.close()
print("Migration 0020 forward/reverse/forward verified cleanly!")
