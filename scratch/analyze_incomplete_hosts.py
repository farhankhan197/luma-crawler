import sqlite3

c = sqlite3.connect("db.sqlite3")

# All incomplete hosts
incomplete = c.execute("""
    SELECT id, luma_id, kind, name, timezone, past_events_scope, first_seen_at
    FROM lumacrawl_host
    WHERE past_events_complete = 0
""").fetchall()

# Pending history targets
pending_targets = c.execute("""
    SELECT luma_id, kind, status, depth, country, discovered_from_id
    FROM lumacrawl_crawltarget
    WHERE kind IN ('calendar_history', 'profile_history') AND status = 'pending'
""").fetchall()
pending_luma_set = set(r[0] for r in pending_targets if r[0])

no_pending = [h for h in incomplete if h[1] not in pending_luma_set]
print(f"Total incomplete: {len(incomplete)}")
print(f"Incomplete with pending history target: {len(incomplete) - len(no_pending)}")
print(f"Incomplete with NO pending history target: {len(no_pending)}")

# Load all targets for these no-pending hosts
all_targets_for_hosts = {}
for r in c.execute("SELECT id, luma_id, kind, status, depth, country, discovered_from_id FROM lumacrawl_crawltarget").fetchall():
    if r[1]:
        all_targets_for_hosts.setdefault(r[1], []).append(r)

split = {
    "scope": [],
    "depth_limit": [],
    "never_enqueued": [],
}

for h in no_pending:
    hid, luma_id, kind, name, tz, scope, seen_at = h
    targets = all_targets_for_hosts.get(luma_id, [])
    
    # Check if any target reached depth limit
    hit_depth = any(t[4] is not None and t[4] >= 10 for t in targets)
    
    # Check if host or its targets are out-of-scope (non-India)
    # Host timezone not India, or country not IN
    is_foreign_tz = bool(tz and tz.strip().lower() not in ("asia/kolkata", "asia/calcutta"))
    has_in_country = any(t[5] == "IN" for t in targets)
    
    # Check if history target was never enqueued
    has_history_target = any(t[2] in ('calendar_history', 'profile_history') for t in targets)
    
    if hit_depth:
        split["depth_limit"].append(h)
    elif not has_history_target:
        # Why was it never enqueued?
        # If it's a foreign host discovered in an event where country was non-IN or empty without India host
        if is_foreign_tz and not has_in_country:
            split["scope"].append(h)
        else:
            split["never_enqueued"].append(h)
    else:
        # Had a history target, but not pending
        split["never_enqueued"].append(h)

print("\nBreakdown of incomplete hosts with NO pending history target:")
print(f"  Scope (foreign timezone / non-India host): {len(split['scope'])}")
print(f"  Depth limit (depth >= max_depth): {len(split['depth_limit'])}")
print(f"  Never enqueued (discovered prior to backfill / personal calendars / etc.): {len(split['never_enqueued'])}")

# Check kinds
kinds_no_pending = {}
for h in no_pending:
    kinds_no_pending[h[2]] = kinds_no_pending.get(h[2], 0) + 1
print(f"\nHost kinds with no pending target: {kinds_no_pending}")

c.close()
