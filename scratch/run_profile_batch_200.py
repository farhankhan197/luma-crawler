"""scratch/run_profile_batch_200.py

Orchestrator for profile-only backfill batch of 200 requests:
- crawl_luma --scope IN --online-event-rule strict --only profiles --request-budget 200 --delay 5.0
- Measures new events discovered per profile request to evaluate profile yield.
"""
import datetime
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root))

db_file = repo_root / "db.sqlite3"
assert db_file.exists(), f"Database file {db_file} does not exist!"

print("=" * 70)
print("PROFILE-ONLY BATCH (200 REQUEST BUDGET, SCOPE=IN, RULE=STRICT)")
print("=" * 70)

# Connect and collect baseline statistics
conn = sqlite3.connect(str(db_file), timeout=30.0)
conn.row_factory = sqlite3.Row

# Reset CrawlControl to running
conn.execute("UPDATE lumacrawl_crawlcontrol SET state='running', pause_reason='' WHERE id=1")
conn.commit()

initial_hosts = conn.execute("SELECT count(*) as c FROM lumacrawl_host").fetchone()["c"]
initial_cals = conn.execute("SELECT count(*) as c FROM lumacrawl_host WHERE kind='calendar'").fetchone()["c"]
initial_users = conn.execute("SELECT count(*) as c FROM lumacrawl_host WHERE kind='user'").fetchone()["c"]
initial_events = conn.execute("SELECT count(*) as c FROM lumacrawl_event").fetchone()["c"]
initial_targets = conn.execute("SELECT count(*) as c FROM lumacrawl_crawltarget").fetchone()["c"]
pending_profiles = conn.execute(
    "SELECT count(*) as c FROM lumacrawl_crawltarget WHERE kind='profile_history' AND status='pending'"
).fetchone()["c"]
existing_event_ids = set(r["luma_id"] for r in conn.execute("SELECT luma_id FROM lumacrawl_event").fetchall())

conn.close()

print(f"Initial Baseline Stats:")
print(f"  Hosts:            {initial_hosts:,} (Calendars: {initial_cals:,}, Users: {initial_users:,})")
print(f"  Events:           {initial_events:,}")
print(f"  Targets:          {initial_targets:,} (Pending profile_history: {pending_profiles:,})")
print(f"Starting crawl at {datetime.datetime.now(datetime.timezone.utc).isoformat()} ...\n")

cmd = [
    sys.executable,
    "-u",
    "manage.py",
    "crawl_luma",
    "--scope", "IN",
    "--online-event-rule", "strict",
    "--only", "profiles",
    "--request-budget", "200",
    "--delay", "5.0",
]

env = os.environ.copy()
env["DJANGO_SETTINGS_MODULE"] = "config.settings"
env["CRAWLER_CONTACT_EMAIL"] = "farhankhan.code@gmail.com"

log_file_path = repo_root / "docs" / "live_profile_batch_200.log"
log_file_path.parent.mkdir(parents=True, exist_ok=True)

start_time = time.time()
req_count = 0
sweep_requests = []
stop_rules_hit = []
unexpected_fields = []
duplicate_ids = []

with open(log_file_path, "w", encoding="utf-8") as log_f:
    proc = subprocess.Popen(
        cmd,
        cwd=str(repo_root),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    for line in proc.stdout:
        log_f.write(line)
        log_f.flush()

        # Parse SWEEP_REQ logs
        if "[SWEEP_REQ]" in line:
            req_count += 1
            # url=... status=... latency_ms=... events=... has_more=... next_cursor=...
            m = re.search(
                r"url=(?P<url>\S+)\s+status=(?P<status>\d+)\s+latency_ms=(?P<latency>[\d\.]+)\s+events=(?P<events>\d+)\s+has_more=(?P<has_more>\S+)\s+next_cursor=(?P<cursor>\S+)",
                line,
            )
            if m:
                info = m.groupdict()
                info["req_num"] = req_count
                sweep_requests.append(info)
                if req_count % 20 == 0 or req_count == 1:
                    print(
                        f"  [Req {req_count:3d}] status={info['status']} latency={float(info['latency']):.1f}ms "
                        f"events={info['events']} has_more={info['has_more']} url={info['url'][:70]}..."
                    )

        if "STOPPING RULE" in line or "STOPPING CRAWL" in line:
            print(f"  *** STOP RULE TRIGGERED: {line.strip()} ***")
            stop_rules_hit.append(line.strip())

        if "UNEXPECTED_FIELD" in line:
            unexpected_fields.append(line.strip())

    proc.wait()

duration = time.time() - start_time
print(f"\nCrawl finished in {duration:.2f}s with exit code {proc.returncode}.")

# Post-crawl DB stats
conn = sqlite3.connect(str(db_file), timeout=30.0)
conn.row_factory = sqlite3.Row

final_hosts = conn.execute("SELECT count(*) as c FROM lumacrawl_host").fetchone()["c"]
final_cals = conn.execute("SELECT count(*) as c FROM lumacrawl_host WHERE kind='calendar'").fetchone()["c"]
final_users = conn.execute("SELECT count(*) as c FROM lumacrawl_host WHERE kind='user'").fetchone()["c"]
final_events = conn.execute("SELECT count(*) as c FROM lumacrawl_event").fetchone()["c"]
final_targets = conn.execute("SELECT count(*) as c FROM lumacrawl_crawltarget").fetchone()["c"]
remaining_pending_profiles = conn.execute(
    "SELECT count(*) as c FROM lumacrawl_crawltarget WHERE kind='profile_history' AND status='pending'"
).fetchone()["c"]
in_progress_count = conn.execute(
    "SELECT count(*) as c FROM lumacrawl_crawltarget WHERE status='in_progress'"
).fetchone()["c"]

# Examine new events saved
new_events_query = conn.execute(
    "SELECT luma_id, name, city, country, timezone, is_out_of_scope FROM lumacrawl_event WHERE rowid > ?",
    (initial_events,),
).fetchall()
new_events_saved = [dict(r) for r in new_events_query]

# Verify duplicates
all_event_ids = [r["luma_id"] for r in conn.execute("SELECT luma_id FROM lumacrawl_event").fetchall()]
dup_count = len(all_event_ids) - len(set(all_event_ids))

conn.close()

# Analysis
events_returned_by_api = sum(int(r["events"]) for r in sweep_requests)
new_events_count = final_events - initial_events
new_hosts_count = final_hosts - initial_hosts
new_events_per_request = (new_events_count / req_count) if req_count else 0.0

latencies = [float(r["latency"]) for r in sweep_requests] if sweep_requests else [0.0]
latencies.sort()
p50 = latencies[len(latencies) // 2] if latencies else 0.0
p95 = latencies[int(len(latencies) * 0.95)] if latencies else 0.0

report = {
    "run_timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "duration_seconds": round(duration, 2),
    "exit_code": proc.returncode,
    "requests_issued": req_count,
    "requests_budget": 200,
    "events_returned_by_api": events_returned_by_api,
    "new_events_saved": new_events_count,
    "new_events_per_request": round(new_events_per_request, 4),
    "hosts_growth": {
        "initial": initial_hosts,
        "final": final_hosts,
        "delta": new_hosts_count,
    },
    "events_growth": {
        "initial": initial_events,
        "final": final_events,
        "delta": new_events_count,
    },
    "profile_targets": {
        "initial_pending": pending_profiles,
        "final_pending": remaining_pending_profiles,
        "swept": pending_profiles - remaining_pending_profiles,
    },
    "in_progress_targets_remaining": in_progress_count,
    "duplicate_luma_ids": dup_count,
    "latency_ms": {
        "min": min(latencies) if latencies else 0,
        "p50": p50,
        "p95": p95,
        "max": max(latencies) if latencies else 0,
    },
    "stop_rule_firings": len(stop_rules_hit),
    "unexpected_fields": len(unexpected_fields),
}

report_path = repo_root / "scratch" / "live_profile_batch_200_report.json"
with open(report_path, "w", encoding="utf-8") as f:
    json.dump(report, f, indent=2)

print("\n" + "=" * 70)
print("BATCH REPORT SUMMARY:")
print(f"  Requests made:             {req_count} (Budget: 200)")
print(f"  Duration:                  {duration:.2f}s ({duration/60:.1f} min)")
print(f"  API events returned:       {events_returned_by_api}")
print(f"  New events saved:          {new_events_count}")
print(f"  New events per request:    {new_events_per_request:.4f}")
print(f"  Hosts growth:              +{new_hosts_count}")
print(f"  Duplicate luma_ids:        {dup_count}")
print(f"  Leftover in-progress:      {in_progress_count}")
print(f"  Report saved to:           {report_path}")
print("=" * 70)
