import sqlite3

c = sqlite3.connect("db.sqlite3")
total_hosts = c.execute("SELECT count(*) FROM lumacrawl_host").fetchone()[0]
incomplete_hosts = c.execute("SELECT count(*) FROM lumacrawl_host WHERE past_events_complete = 0").fetchone()[0]
complete_hosts = c.execute("SELECT count(*) FROM lumacrawl_host WHERE past_events_complete = 1").fetchone()[0]

print(f"Total Hosts: {total_hosts}")
print(f"Complete: {complete_hosts}")
print(f"Incomplete: {incomplete_hosts}")

# Load all pending target luma_ids
pending_targets = c.execute("""
    SELECT luma_id, kind, status, depth, country 
    FROM lumacrawl_crawltarget 
    WHERE kind IN ('calendar_history', 'profile_history') AND status = 'pending'
""").fetchall()
pending_luma_ids = set(r[0] for r in pending_targets if r[0])
print(f"Pending history targets count: {len(pending_targets)}, unique luma_ids: {len(pending_luma_ids)}")

# Load all history targets regardless of status
all_history_targets = c.execute("""
    SELECT luma_id, kind, status, depth, country 
    FROM lumacrawl_crawltarget 
    WHERE kind IN ('calendar_history', 'profile_history')
""").fetchall()
history_by_luma = {}
for r in all_history_targets:
    history_by_luma.setdefault(r[0], []).append(r)

# Load all other targets for hosts
other_targets = c.execute("""
    SELECT luma_id, kind, status, depth, country 
    FROM lumacrawl_crawltarget 
    WHERE kind NOT IN ('calendar_history', 'profile_history')
""").fetchall()
other_by_luma = {}
for r in other_targets:
    other_by_luma.setdefault(r[0], []).append(r)

# Load all incomplete hosts
incomplete_host_rows = c.execute("SELECT id, luma_id, kind, name, timezone, past_events_scope FROM lumacrawl_host WHERE past_events_complete = 0").fetchall()

no_pending = []
for h in incomplete_host_rows:
    hid, luma_id, kind, name, tz, scope = h
    if luma_id not in pending_luma_ids:
        no_pending.append(h)

print(f"Incomplete hosts with NO pending target: {len(no_pending)}")

# Categorize reasons:
# 1. Never enqueued: no history target was ever created for this host
# 2. Scope: history target exists or host was marked/filtered out by scope
# 3. Depth limit: target exists at max depth or depth reached
reasons = {
    "never_enqueued": [],
    "target_done_but_incomplete": [],
    "target_failed": [],
    "depth_limit": [],
    "scope_dropped": [],
    "other": []
}

for h in no_pending:
    hid, luma_id, kind, name, tz, scope = h
    hist = history_by_luma.get(luma_id, [])
    oth = other_by_luma.get(luma_id, [])
    
    if not hist:
        # Check if depth was capped in other targets or never enqueued
        if any(t[3] is not None and t[3] >= 3 for t in oth):
            reasons["depth_limit"].append(h)
        else:
            reasons["never_enqueued"].append(h)
    else:
        # A history target exists, but status is not pending
        statuses = [t[2] for t in hist]
        depths = [t[3] for t in hist]
        if any(d is not None and d >= 3 for d in depths):
            reasons["depth_limit"].append(h)
        elif "failed" in statuses:
            reasons["target_failed"].append(h)
        elif "done" in statuses:
            reasons["target_done_but_incomplete"].append(h)
        else:
            reasons["other"].append((h, statuses))

print("\nBreakdown of incomplete hosts without pending history targets:")
for k, v in reasons.items():
    print(f"  {k}: {len(v)}")

c.close()
