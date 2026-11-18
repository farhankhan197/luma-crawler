# Spec 007: Operations and Hardening — Status

**Status:** Completed and Verified  
**Date:** 2026-11-18  
**Pre-requisites:** Spec 006 accepted and merged to `main`.  
**Safety Scope:** Strictly no crawling, no live publishing, no real Instagram credentials, and no external server access. All proofs executed locally on scratch databases.

---

## Requirements Traceability & Verification

| Requirement | Description | Status | Verification Evidence |
| :--- | :--- | :--- | :--- |
| **REQ-007-01** | Docker Compose deployment (web, scheduler, db, caddy) behind TLS proxy with DEBUG off, secure cookies, and WSL compatibility. | **Completed** | `Dockerfile`, `docker-compose.yml`, `Caddyfile`, `.env.example`, `config/settings.py` deploy hardening. |
| **REQ-007-02** | Production PostgreSQL migration with table-by-table row count verification. | **Completed** | `scripts/migrate_sqlite_to_pg.py`, `scripts/verify_pg_migration.py`, tested on local scratch PG (`luma_scratch_migrate_test`): 45 tables and 109,351 rows matched 100%. `tests/test_spec007_pg_migration.py` passed. |
| **REQ-007-03** | Automated nightly backups with 14 daily and 8 weekly retention pruning, off-server target support, restore verification, and admin Backups page. | **Completed** | `lumacrawl/backups.py`, `create_backup`, `restore_backup`, `/system/backups/`, `tests/test_spec007_backups.py` (3 passed). |
| **REQ-007-04** | Fernet encrypted token storage (`FIELD_ENCRYPTION_KEY`), automated key rotation command (`rotate_encryption_key`), and secrets masking. | **Completed** | `lumacrawl/crypto.py`, `accounts/migrations/0005`, `tests/test_spec007_encryption.py` (3 passed). |
| **REQ-007-05** | Health page with 8 checks (web, scheduler, crawler, db, backup, queue, disk, app version) with traffic lights. | **Completed** | `accounts/system_views.py` (`health`), `/system/health/`, `tests/test_spec007_pages.py`. |
| **REQ-007-06** | Multi-channel alerts (email + webhook) for run failure/pause, backup failure, heartbeat missing > 5m, disk > 85%, and post failure. | **Completed** | `lumacrawl/alerts.py`, `tests/test_spec007_alerts.py` (4 passed). |
| **REQ-007-07** | Notifications and System Settings pages with masked secrets, retention periods, and thresholds. | **Completed** | `/system/settings/`, `/notifications/`, `tests/test_spec007_pages.py`. |
| **REQ-007-08** | Structured logging, plain error pages (`404.html`, `500.html`), and no technical traces in production UI. | **Completed** | `accounts/templates/404.html`, `accounts/templates/500.html`. |
| **REQ-007-09** | Retention job trimming raw JSON on past events older than 180 days; host purge command (`purge_host`). | **Completed** | `lumacrawl/retention.py`, `trim_past_event_json.py`, `tests/test_spec007_retention.py` (2 passed). |
| **REQ-007-10** | Security review: `manage.py check --deploy` passing (0 issues), dependency audit (`pip-audit`), login throttling, CSRF, clickjacking, and upload limits. | **Completed** | `docs/security-review.md`, `manage.py check --deploy` (0 issues), settings upload caps. |
| **REQ-007-11** | List pages and exports stay responsive with 100,000 events and 300,000 links on scratch database. | **Completed** | `scratch/load_benchmark.py`, `docs/load-check.md` (p95: 981 ms < 1000 ms, streaming export: 1.35 MB bounded memory). |
| **REQ-007-12** | Plain-language runbook (`docs/runbook.md`) for non-programmers and go-live prerequisites (`docs/go-live.md`) before Spec 008. | **Completed** | `docs/runbook.md`, `docs/go-live.md`. |

---

## Test Suite Summary
- `pytest -k spec007`: **17 tests passed, 0 failures**.
- `scripts/check_secrets.py`: **Passed (0 secrets leaked)**.
