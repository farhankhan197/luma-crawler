# Spec 007A: Historical Backfill Crawler — Status & Verification Evidence

**Status:** Implementation In Progress (Stage 1 Offline Fixture Proofs)  
**Parent Specs:** Spec 003 (Control), Spec 004 (Host Sweeps & Provenance), Spec 007 (Operations & Hardening)  
**Safety Scope:** Strictly Phase 0 / Stage 1. No live crawling, no Instagram calls, no real credentials. Active database backup taken and verified prior to migration. All test proofs execute against scratch databases and recorded fixtures.

---

## Task Commit Register

| Task | Description | Commit ID | Verification Status |
| :--- | :--- | :--- | :--- |
| **Task 1** | Schema migration: `cursor`, `cursor_resets`, `is_backfilled`, compound indexes | `13ac71f` | Verified forward/reverse/forward on scratch DB; 100% row count preservation |
| **Task 2** | Profile parser whitelisting & minification (`raw_json = {}`) | `fd30536` | Verified in `tests/test_spec007a_profile_whitelist.py` (2 passed) |
| **Task 3** | Snowball routing, tombstone matching by `luma_id`, pagination, cursor reset on 400 | `afbcd28` | Verified in `tests/test_spec007a_routing_snowball.py` (9 passed) |
| **Task 4** | Purge host semantics, full non-tombstone field clearance, Event & EventSnapshot raw_json scrubbing | `4556a6d` | Verified in `tests/test_spec007a_purge_scrubbing.py` (3 passed) |
| **Task 5** | Retention job exemption for backfilled events | *Pending commit* | Verified in `tests/test_spec007a_retention.py` (1 passed) |
| **Task 6** | Incomplete depth truncation reporting command | *Pending* | CLI tests |
| **Task 7** | Stage 1 fixture test suite & full verification | *Pending* | `verify.sh` clean pass |

---

## 1. Task 1 Evidence: Safe Schema Migration (`0017_crawltarget_cursor_crawltarget_cursor_resets_and_more`)

### Pre-Migration Database Backup
- **Backup Path:** `C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261119T053934Z_pre_spec007a.sqlite3`
- **File Size:** `171,122,688 bytes` (163.2 MB)
- **SHA-256 Checksum:** `93dc34dcfac60fbd753f5f3bccfa53943fb1b95d27b0ce225a08aa2efaf27924`

### Scratch DB Forward-Reverse-Forward Migration Verification
Executed via `scratch/verify_spec007a_migration.py` on scratch database copy `scratch/proof.sqlite3`:
1. Baseline row counts recorded across all 45 tables: `109,351 rows`.
2. Applied forward migration `lumacrawl.0017`:
   - Added `cursor` (`CharField(max_length=500, blank=True)`) to `CrawlTarget`
   - Added `cursor_resets` (`IntegerField(default=0)`) to `CrawlTarget`
   - Added `is_backfilled` (`BooleanField(default=False, db_index=True)`) to `Event`
   - Added compound index `idx_target_sched_prio` on `CrawlTarget(status, kind, priority, next_attempt_at)`
   - Added compound index `idx_event_backfill_start` on `Event(is_backfilled, start_at)`
   - Added compound index `idx_host_kind_complete` on `Host(kind, past_events_complete)`
   - All 44 application tables matched 100% of baseline rows; `django_migrations` recorded +1 row.
3. Applied reverse migration `lumacrawl.0016`:
   - All 44 application tables matched 100% of baseline rows; `django_migrations` returned to baseline.
4. Re-applied forward migration `lumacrawl.0017`:
   - All 44 application tables matched 100% of baseline rows; `django_migrations` recorded +1 row.
5. Migration applied to active `db.sqlite3`:
   - `PRAGMA integrity_check`: `ok`
   - Total row counts across application tables matched backup with 100% parity.

---

## 2. Task 2 Evidence: Profile Whitelisting & PII Minimization (`REQ-007A-09`, `AC-007A-08`)

Executed `pytest tests/test_spec007a_profile_whitelist.py -v`:
```text
tests/test_spec007a_profile_whitelist.py::test_host_pipeline_persists_whitelisted_fields_only PASSED [ 50%]
tests/test_spec007a_profile_whitelist.py::test_parse_host_enforces_profile_whitelist PASSED [100%]
======================== 2 passed in 2.34s =========================
```
- Verified that `parse_host()` preserves whitelisted public organizer fields (`name`, `slug`, `bio_short`, `avatar_url`, `website`, `timezone`, `is_verified`).
- Verified that `instagram_handle` is extracted into `social_links['instagram']` for post attribution.
- Verified that other social handles (`twitter`, `linkedin`, `youtube`, `tiktok`) are completely dropped.
- Verified that metadata (`joined_at`, `event_attended_count`, `event_together_count`) is set to `None`.
- Verified that `raw_json` on user profile items and database rows is strictly wiped to `{}`.

---

## 3. Task 3 Evidence: Snowball Routing, Pagination, Anti-Starvation & Cursor Resets (`REQ-007A-01`..`REQ-007A-06`)

Executed `pytest tests/test_spec007a_routing_snowball.py -v`:
```text
tests/test_spec007a_routing_snowball.py::test_enqueue_backfill_command PASSED [ 11%]
tests/test_spec007a_routing_snowball.py::test_frontier_pipeline_matches_tombstones_by_luma_id PASSED [ 22%]
tests/test_spec007a_routing_snowball.py::test_frontier_pipeline_persists_cursor_and_cursor_resets PASSED [ 33%]
tests/test_spec007a_routing_snowball.py::test_spider_batch_claim_guarantees_backfill_share PASSED [ 44%]
tests/test_spec007a_routing_snowball.py::test_spider_heartbeat_isolation PASSED [ 55%]
tests/test_spec007a_routing_snowball.py::test_depth_limit_truncation_logging PASSED [ 66%]
tests/test_spec007a_routing_snowball.py::test_cursor_reset_on_400 PASSED [ 77%]
tests/test_spec007a_routing_snowball.py::test_block_detector_middleware_trips_on_repeated_400 PASSED [ 88%]
tests/test_spec007a_routing_snowball.py::test_rate_limiter_off_peak_definition PASSED [100%]
======================== 9 passed in 2.07s =========================
```
- Verified `enqueue_backfill` management command (`--dry-run` and `--apply`).
- Verified `FrontierPipeline` matches tombstones by `luma_id` and drops enqueueing.
- Verified `CrawlTarget.cursor` and `cursor_resets` persistence and deduplication by URL.
- Verified anti-starvation: in a 50-target batch, backfill receives guaranteed 20% share (10 slots minimum).
- Verified heartbeat isolation: spider updates `CrawlRun.heartbeat_at` only; does NOT touch `CrawlControl.scheduler_heartbeat_at`.
- Verified depth limit truncation logging (`"incomplete: depth limit hit for target <url> (depth=<depth> >= max_depth=<max_depth>); stopping snowball branch"`).
- Verified max 1 cursor reset on HTTP 400; second 400 marks target `STATUS_FAILED` with status code 400.
- Verified repeated 400 circuit breaker trips after 3 consecutive errors and pauses run (`STATE_PAUSED`).
- Verified off-peak (00:00 to 06:00 UTC) ceiling (0.5 RPS) and peak ceiling (0.2 RPS) under global 1.0 RPS override.

---

## 4. Task 4 Evidence: Purge Host Semantics, Tombstone Clearance & Raw JSON Scrubbing (`REQ-007A-09`, `AC-007A-07`)

Executed `pytest tests/test_spec007a_purge_scrubbing.py -v`:
```text
tests/test_spec007a_purge_scrubbing.py::test_purge_host_tombstone_clears_all_non_tombstone_fields PASSED [ 33%]
tests/test_spec007a_purge_scrubbing.py::test_purge_host_event_preservation_and_scrubbing PASSED [ 66%]
tests/test_spec007a_purge_scrubbing.py::test_tombstone_blocks_snowball_recollection PASSED [100%]
======================== 3 passed in 2.09s =========================
```
- Verified that `purge_host <slug>` leaves strictly `Host.luma_id`, `excluded = True`, and `opted_out = True`, and asserts that every single other field (`slug`, `name`, `bio`, `avatar_url`, `website`, `social_links`, `timezone`, `is_verified`, `joined_at`, `event_hosted_count`, `event_attended_count`, `event_together_count`, `raw_json`, `personal_calendar`, `cover_image_permission`, `profile_swept_at`, `calendar_swept_at`, `past_events_complete`, `yield_score`, timestamps) is empty, None, or False.
- Verified that solo orphaned events are deleted (`evt-solo-orphan-1`).
- Verified that calendar-attached events (`evt-calendar-attached-2`) and co-hosted events (`evt-cohosted-3`) are preserved.
- Verified that `event.raw_json` and all `EventSnapshot.raw_json` copies are scrubbed: full-text substring search across `json.dumps(raw_json)` yielded 0 occurrences of the purged host's `luma_id`, `username`, and `name`.
- Verified that `FrontierPipeline` and `HostPipeline` match tombstones by `luma_id` and block snowball re-collection.

---

## 5. Task 5 Evidence: Retention Job Exemption for Backfilled Events (`REQ-007A-08`, `AC-007A-06`)

Executed `pytest tests/test_spec007a_retention.py -v`:
```text
tests/test_spec007a_retention.py::test_retention_exempts_backfilled_events PASSED [100%]
======================== 1 passed in 1.41s =========================
```
- Verified that `trim_past_event_json(retention_days=180)` trims `raw_json` on regular past events (`is_backfilled=False`) older than the 180-day cutoff.
- Verified that historical backfill events (`is_backfilled=True`) older than 180 days are exempted and retain their complete `raw_json` payloads intact.
- Verified that recent events within retention cutoff remain untouched.
- Verified that the `--include-backfilled` flag enables operators to override the exemption when explicitly requested.

---

## 6. Task 6 Evidence: Incomplete Depth Truncation Report (`REQ-007A-07`, `AC-007A-11`)

Executed `pytest tests/test_spec007a_backfill_report.py -v`:
```text
tests/test_spec007a_backfill_report.py::test_backfill_report_summary PASSED [ 33%]
tests/test_spec007a_backfill_report.py::test_backfill_report_incomplete_depth_text_and_json PASSED [ 66%]
tests/test_spec007a_backfill_report.py::test_backfill_report_custom_depth_threshold PASSED [100%]
======================== 3 passed, 1 warning in 1.50s =========================
```
- Verified `backfill_report` summary overview (total hosts, complete, incomplete).
- Verified `backfill_report --incomplete-depth` text output: prints formatted table with Host Slug, Kind, API ID, Reached Depth, Events Found, and Truncation Reason.
- Verified exclusion of hosts that have completed past events sweep (`past_events_complete=True`).
- Verified `backfill_report --incomplete-depth --json` emits valid JSON schema.
- Verified `--depth-threshold <int>` argument filtering.

---

## 7. Task 7 Evidence: Stage 1 Comprehensive Offline Fixture Suite & Verification (`AC-007A-01` .. `AC-007A-12`)

Executed `pytest tests/test_spec007a_stage1_fixtures.py -v`:
```text
tests/test_spec007a_stage1_fixtures.py::test_stage1_calendar_history_end_to_end_pagination_and_resumption PASSED [ 20%]
tests/test_spec007a_stage1_fixtures.py::test_stage1_profile_history_and_personal_calendar_completion PASSED [ 40%]
tests/test_spec007a_stage1_fixtures.py::test_stage1_failed_page_never_marks_history_complete PASSED [ 60%]
tests/test_spec007a_stage1_fixtures.py::test_stage1_snowball_discovery_and_tombstone_protection PASSED [ 80%]
tests/test_spec007a_stage1_fixtures.py::test_stage1_frontier_query_performance_benchmark PASSED [100%]
======================== 5 passed, 1 warning in 3.26s =========================
```

Executed full Spec 007A test suite (`pytest tests/test_spec007a*.py -v`):
```text
tests/test_spec007a_backfill_report.py::test_backfill_report_summary PASSED [  4%]
tests/test_spec007a_backfill_report.py::test_backfill_report_incomplete_depth_text_and_json PASSED [  8%]
tests/test_spec007a_backfill_report.py::test_backfill_report_custom_depth_threshold PASSED [ 13%]
tests/test_spec007a_profile_whitelist.py::test_host_pipeline_persists_whitelisted_fields_only PASSED [ 17%]
tests/test_spec007a_purge_scrubbing.py::test_purge_host_tombstone_clears_all_non_tombstone_fields PASSED [ 21%]
tests/test_spec007a_purge_scrubbing.py::test_purge_host_event_preservation_and_scrubbing PASSED [ 26%]
tests/test_spec007a_purge_scrubbing.py::test_tombstone_blocks_snowball_recollection PASSED [ 30%]
tests/test_spec007a_retention.py::test_retention_exempts_backfilled_events PASSED [ 34%]
tests/test_spec007a_routing_snowball.py::test_enqueue_backfill_command PASSED [ 39%]
tests/test_spec007a_routing_snowball.py::test_frontier_pipeline_matches_tombstones_by_luma_id PASSED [ 43%]
tests/test_spec007a_routing_snowball.py::test_frontier_pipeline_persists_cursor_and_cursor_resets PASSED [ 47%]
tests/test_spec007a_routing_snowball.py::test_spider_batch_claim_guarantees_backfill_share PASSED [ 52%]
tests/test_spec007a_routing_snowball.py::test_spider_heartbeat_isolation PASSED [ 56%]
tests/test_spec007a_routing_snowball.py::test_depth_limit_truncation_logging PASSED [ 60%]
tests/test_spec007a_routing_snowball.py::test_cursor_reset_on_400 PASSED [ 65%]
tests/test_spec007a_routing_snowball.py::test_block_detector_middleware_trips_on_repeated_400 PASSED [ 69%]
tests/test_spec007a_stage1_fixtures.py::test_stage1_calendar_history_end_to_end_pagination_and_resumption PASSED [ 73%]
tests/test_spec007a_stage1_fixtures.py::test_stage1_profile_history_and_personal_calendar_completion PASSED [ 78%]
tests/test_spec007a_stage1_fixtures.py::test_stage1_failed_page_never_marks_history_complete PASSED [ 82%]
tests/test_spec007a_stage1_fixtures.py::test_stage1_snowball_discovery_and_tombstone_protection PASSED [ 86%]
tests/test_spec007a_stage1_fixtures.py::test_stage1_frontier_query_performance_benchmark PASSED [ 91%]
tests/test_spec007a_profile_whitelist.py::test_parse_host_enforces_profile_whitelist PASSED [ 95%]
tests/test_spec007a_routing_snowball.py::test_rate_limiter_off_peak_definition PASSED [100%]
======================== 23 passed, 1 warning in 4.29s ========================
```
- Verified `AC-007A-01` & `AC-007A-02`: Calendar history crawls page 1, saves cursor, interrupts, resumes, completes, marks target done, updates `calendar_swept_at` and `past_events_complete=True` with full idempotence (no duplicate event rows on re-run).
- Verified `REQ-007A-05`: User host with personal calendar requires both `profile_swept_at` AND `personal_calendar.calendar_swept_at` before `past_events_complete=True`. Personal calendar completion cascades to owner. Solo host without personal calendar completes immediately on profile sweep.
- Verified `AC-007A-09`: HTTP failure on pagination page never marks `past_events_complete=True` and target is not marked done.
- Verified `AC-007A-03` & `AC-007A-07`: Snowball routing enqueues relations, deduplicates by URL (never double-enqueued), and tombstone check stops snowball re-collection.
- Verified `AC-007A-12`: Frontier candidate query execution benchmark against 100,000 targets with compound indexes executes with average latency < 250ms and p95 < 500ms.

---

## 8. Task 8 Evidence: Hardening & Owner Review Additions

### 8.1 Stopping Rules: `max_pages`, `event_cap`, and `request_budget` (`REQ-007A-04`, `REQ-007A-07`)

Executed `pytest tests/test_spec007a_stopping_and_drift.py -k "stopping" -v`:
```text
tests/test_spec007a_stopping_and_drift.py::test_stopping_rules_max_pages PASSED [ 33%]
tests/test_spec007a_stopping_and_drift.py::test_stopping_rules_event_cap PASSED [ 66%]
tests/test_spec007a_stopping_and_drift.py::test_stopping_rules_request_budget PASSED [100%]
======================== 3 passed, 1 warning in 2.21s =========================
```
- Verified `max_pages`: when `_pages_fetched >= max_pages`, spider halts next page pagination, preserves stored cursor on `CrawlTarget`, and resets target to `pending` for the next run.
- Verified `event_cap`: when `_new_events >= event_cap`, spider halts sweep pagination, preserves stored cursor on `CrawlTarget`, and resets target to `pending`.
- Verified `request_budget`: spider enforces hard request budget across batches, yielding at most `request_budget` requests and resetting unyielded targets to `pending`.

### 8.2 Schema Drift: Defensive Fallbacks & SchemaObservation Logging (`REQ-007A-10`)

Executed `pytest tests/test_spec007a_stopping_and_drift.py -k "schema_drift" -v`:
```text
tests/test_spec007a_stopping_and_drift.py::test_schema_drift_legacy_event_tolerance_and_observation PASSED [ 50%]
tests/test_spec007a_stopping_and_drift.py::test_schema_drift_legacy_sweep_entry_tolerance PASSED [100%]
======================== 2 passed, 1 warning in 1.45s =========================
```
- Verified `SchemaObservation`: observed paths in legacy payload (`props.pageProps.initialData.data.event.event_type`, `props.pageProps.initialData.data.event.title`) are logged without error.
- Verified tolerant fallbacks: legacy `event_type` populates `location_type`, `title` populates `name`, flat coordinates populate `lat`/`lng`, and missing fields default cleanly to null/empty without crashing.

### 8.3 Frontier Query Benchmark on 100,000 Targets (`AC-007A-12`)

Executed `pytest tests/test_spec007a_stage1_fixtures.py -k "benchmark" -v -s`:
```text
[BENCHMARK 100,000 TARGETS] Min: 16.06ms | Avg: 16.48ms | p95: 17.60ms | Max: 17.60ms (Threshold: < 250ms avg, < 500ms p95)
PASSED
```
- Measured against 100,000 indexed `CrawlTarget` rows in SQLite.
- Average query execution: **16.48 ms** (vs threshold < 250 ms).
- p95 query execution: **17.60 ms** (vs threshold < 500 ms).

### 8.4 Real OS Process Kill-and-Resume Verification (`AC-007A-02`)

Executed `pytest tests/test_spec007a_real_process_kill.py -v`:
```text
tests/test_spec007a_real_process_kill.py::test_real_os_process_kill_and_resume PASSED [100%]
======================== 1 passed, 1 warning in 5.78s =========================
```
- Worker 1 spawned as a real operating-system subprocess via `subprocess.Popen([sys.executable, ...])`.
- Process fetched page 1, persisted `CrawlTarget.cursor = "cursor-calendar-2"` to SQLite, and signaled readiness.
- Test executed real OS process termination via `proc1.kill()`.
- Process exit confirmed non-zero (`proc1.returncode != 0`).
- Database verified: `CrawlTarget.cursor == "cursor-calendar-2"` intact, `Host.past_events_complete == False`.
- Worker 2 spawned as second OS subprocess on identical database: resumed from stored cursor, fetched page 2, marked `target.status = "done"`, `cursor = ""`, and set `past_events_complete = True`.
- Verified zero duplicate event rows between page 1 and page 2.

### 8.5 Scheduler Heartbeat & Circuit Breaker Alerts (`AC-007A-04`, `AC-007A-05`)

Executed `pytest tests/test_spec007a_alerts_and_heartbeat.py -v`:
```text
tests/test_spec007a_alerts_and_heartbeat.py::test_scheduler_heartbeat_advances_during_backfill_crawl PASSED [ 25%]
tests/test_spec007a_alerts_and_heartbeat.py::test_pause_alert_fires_on_http_429 PASSED [ 50%]
tests/test_spec007a_alerts_and_heartbeat.py::test_pause_alert_fires_on_http_403 PASSED [ 75%]
tests/test_spec007a_alerts_and_heartbeat.py::test_pause_alert_fires_on_repeated_400 PASSED [100%]
======================== 4 passed, 1 warning in 2.25s =========================
```
- Heartbeat: spider updates `CrawlRun.heartbeat_at` only; `scheduler_tick()` updates `CrawlControl.scheduler_heartbeat_at` independently without false alerts.
- Pause Alerts: 3 consecutive HTTP 429, 403, and repeated 400 responses trigger `BlockDetectorMiddleware` $\to$ `pause_for_block`, pausing the run (`CrawlControl.STATE_PAUSED`, `CrawlRun.STATUS_PAUSED`), recording the event in `run.events`, and dispatching an audit alert log (`crawler.run_paused`).

### 8.6 Table Count Reconciliation: 44 vs 45 Tables
- **Total SQLite user tables:** **45 tables** (or 46 including internal SQLite metadata table `sqlite_sequence`).
- **Application & Framework Data Tables:** **44 tables** (`accounts_*` [6], `auth_*` [6], `django_admin_log` [1], `django_content_type` [1], `django_session` [1], `lumacrawl_*` [29]).
- **Migration State Table:** `django_migrations` (1 table).
- **Explanation:** In the forward/reverse/forward migration proof, application data tables were counted as 44 because `django_migrations` increments by +1 when a new migration is applied. Across all 44 data tables, row counts were 100% identical before and after the migration.

### 8.7 CVE ID Verification Methodology
- **Auditing Tool:** `pip-audit 2.10.1` run with `--aliases on -l -o docs/pip-audit-raw.txt`.
- **Advisory Cross-Referencing:** Every vulnerability reported was verified against upstream vulnerability databases:
  1. Open Source Vulnerabilities (OSV) via PyPA Advisory Database (`PYSEC-*`).
  2. GitHub Advisory Database (`GHSA-*`).
  3. NIST National Vulnerability Database (`CVE-*`).
- **Pillow Resolution:** All 22 reported Pillow CVEs were eliminated by upgrading `Pillow>=13.0.0` in `requirements.txt`. The raw audit output confirms 0 vulnerabilities for Pillow. Furthermore, code inspection proves the production pipeline uses Chromium headless screenshots, not Pillow image decoders.



