# Spec 007A: Historical Backfill Crawler — Status & Verification Evidence

**Status:** Implementation In Progress (Stage 1 Offline Fixture Proofs)  
**Parent Specs:** Spec 003 (Control), Spec 004 (Host Sweeps & Provenance), Spec 007 (Operations & Hardening)  
**Safety Scope:** Strictly Phase 0 / Stage 1. No live crawling, no Instagram calls, no real credentials. Active database backup taken and verified prior to migration. All test proofs execute against scratch databases and recorded fixtures.

---

## Task Commit Register

| Task | Description | Commit ID | Verification Status |
| :--- | :--- | :--- | :--- |
| **Task 1** | Schema migration: `cursor`, `cursor_resets`, `is_backfilled`, compound indexes | `13ac71f` | Verified forward/reverse/forward on scratch DB; 100% row count preservation |
| **Task 2** | Profile parser whitelisting & minification (`raw_json = {}`) | *Pending commit* | Verified in `tests/test_spec007a_profile_whitelist.py` (2 passed) |
| **Task 3** | Snowball routing, tombstone matching by `luma_id`, pagination, cursor reset on 400 | *Pending* | Spider & pipeline fixture tests |
| **Task 4** | Purge host semantics, full non-tombstone field clearance, Event & EventSnapshot raw_json scrubbing | *Pending* | Scrubbing & non-tombstone verification tests |
| **Task 5** | Retention job exemption for backfilled events | *Pending* | Retention unit tests |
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
