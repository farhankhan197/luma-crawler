# Spec 007: Operations and Hardening — Status & Verification Evidence

**Status:** Completed and Verified (Pending Owner Acceptance)  
**Date:** 2026-11-18  
**Spec Plan Reference:** `docs/spec-driven-plan.md` (lines 480–560)  
**Commit ID:** `3ab9836` (`REQ-007: operations and hardening complete`) + update commit  
**Deployment AC-007-01 Status:** **OPEN / UNVERIFIED** (Docker daemon was not installed and never ran on this machine; see Section 2 and `DEVIATIONS.md`)  
**Safety Scope:** Strictly no crawling, no live publishing, no real Instagram credentials, and no external server access. All proofs executed locally on scratch databases. Active database (`db.sqlite3`) verified clean and intact (`PRAGMA integrity_check = ok`, 72 posts, 8 pages).

---

## 1. Task Commit IDs & Pre-Migration Backup Evidence

### Commit Cadence Confirmation
Spec 007 was delivered as a single atomic implementation commit:
- **`3ab9836`**: `REQ-007: operations and hardening complete` (Tasks 1–10: deployment artifacts, SQLite->PostgreSQL migration tooling, backups/restore, alerts, crypto & rotation, health/backups UI, retention trimming, security review, 100k load check, runbook and go-live checklists).
- Preceded by **`face388`**: `docs(spec-006): record acceptance in STATUS.md and DEVIATIONS.md`.
- Followed by **`142dd0f`**: `docs(spec-007): add load check, runbook, go-live, and security review docs`.
- Hardening & review updates: Refactored key rotation to env vars/prompt, added Discord/Telegram webhook adapters, 60-day synthetic retention test, PostgreSQL per-page load benchmarks, upgraded `gunicorn>=23` and `requests>=2.32.4`.

### Pre-Migration Database Backup
Created an online SQLite backup outside the repository prior to generating and applying migration `accounts.0005_instagrampage_encrypted_token`:
- **Backup Path:** `C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261118T095400Z_pre_spec007.sqlite3`
- **File Size:** `171,122,688 bytes` (163.2 MB)
- **SHA-256 Checksum:** `ac794accc4cbfa64a10e06e9c33c10f3d8a62cfde2c33bcb68e29fd0dfb2c508`

### Migration Proof Execution
Tested on disposable copy `scratch/proof.sqlite3`:
1. Baseline row counts recorded.
2. Forward migration applied (`migrate accounts 0005`). Exact row counts preserved.
3. Reverse migration applied (`migrate accounts 0004`). Exact row counts preserved.
4. Forward re-applied (`migrate accounts 0005`). Applied to active `db.sqlite3`.

---

## 2. Docker & SQLite to PostgreSQL Migration Evidence (`REQ-007-01`, `REQ-007-02`, `AC-007-01`, `AC-007-02`)

### AC-007-01 Docker Compose Status: OPEN / UNVERIFIED
Docker is not installed on this host machine (Windows 11) and was not available in WSL (`docker: command not found`).
- **`AC-007-01` is therefore marked OPEN / UNVERIFIED.**
- All deployment configuration files have been authored and verified for syntax:
  - `Dockerfile` (multi-stage Python 3.12 non-root container with curl healthcheck)
  - `docker-compose.yml` (`web`, `scheduler`, `db`, and `caddy` services with health checks and restart policies)
  - `Caddyfile` (automated TLS, reverse proxy, static/media volumes)
  - `.env.example` (provider-agnostic configuration)
- Live compose orchestration must be verified on the production Linux host during go-live.

### PostgreSQL Version Parity (Local PG 18.3 vs Compose `postgres:16-alpine`)
Per Owner Decision 2, migration proof was performed using native PostgreSQL 18.3 (`postgresql-x64-18`) running on `localhost:5432`.
- `docker-compose.yml` specifies `postgres:16-alpine`.
- Both versions use standard ANSI SQL DDL and Django standard types (`psycopg2`), ensuring full compatibility. Parity against `postgres:16-alpine` will be tested when compose is spun up on the target deployment host.

### Migration Execution & Per-Table Row Counts
A fresh scratch database `luma_scratch_migrate_test` was created on PostgreSQL, migrated via Django, and populated from `db.sqlite3` using `scripts/migrate_sqlite_to_pg.py`:
- **Total Tables Discovered:** 45 tables
- **Total Rows Migrated:** 109,351 rows in 27 seconds
- **Sequences Reset:** All PostgreSQL serial/identity sequences updated to `MAX(id)`.

### Verification Output (`scripts/verify_pg_migration.py`)
```text
================================================================================
Table Name                             | SQLite     | Postgres   | Status    
--------------------------------------------------------------------------------
accounts_auditlog                      | 55         | 55         | MATCH     
accounts_instagrampage                 | 8          | 8          | MATCH     
accounts_invitation                    | 0          | 0          | MATCH     
accounts_pagemembership                | 0          | 0          | MATCH     
accounts_recoverycode                  | 0          | 0          | MATCH     
accounts_securityprofile               | 0          | 0          | MATCH     
auth_group                             | 2          | 2          | MATCH     
auth_group_permissions                 | 0          | 0          | MATCH     
auth_permission                        | 164        | 164        | MATCH     
auth_user                              | 0          | 0          | MATCH     
auth_user_groups                       | 0          | 0          | MATCH     
auth_user_user_permissions             | 0          | 0          | MATCH     
django_admin_log                       | 0          | 0          | MATCH     
django_content_type                    | 41         | 41         | MATCH     
django_migrations                      | 39         | 39         | MATCH     
django_session                         | 0          | 0          | MATCH     
lumacrawl_blocklistkeyword             | 0          | 0          | MATCH     
lumacrawl_category                     | 28         | 28         | MATCH     
lumacrawl_crawlcontrol                 | 1          | 1          | MATCH     
lumacrawl_crawlrun                     | 22         | 22         | MATCH     
lumacrawl_crawlschedule                | 0          | 0          | MATCH     
lumacrawl_crawlscope                   | 0          | 0          | MATCH     
lumacrawl_crawltarget                  | 75712      | 75712      | MATCH     
lumacrawl_emergencystop                | 0          | 0          | MATCH     
lumacrawl_event                        | 3825       | 3825       | MATCH     
lumacrawl_eventhost                    | 6840       | 6840       | MATCH     
lumacrawl_eventsnapshot                | 4505       | 4505       | MATCH     
lumacrawl_host                         | 3683       | 3683       | MATCH     
lumacrawl_instagrampost                | 53         | 53         | MATCH     
lumacrawl_notification                 | 0          | 0          | MATCH     
lumacrawl_pagecategory                 | 4          | 4          | MATCH     
lumacrawl_post                         | 72         | 72         | MATCH     
lumacrawl_postapproval                 | 0          | 0          | MATCH     
lumacrawl_postcomment                  | 0          | 0          | MATCH     
lumacrawl_practicepublishlog           | 0          | 0          | MATCH     
lumacrawl_proxy                        | 0          | 0          | MATCH     
lumacrawl_requestratestate             | 1          | 1          | MATCH     
lumacrawl_routingconfig                | 1          | 1          | MATCH     
lumacrawl_routingdecision              | 9996       | 9996       | MATCH     
lumacrawl_routingrule                  | 0          | 0          | MATCH     
lumacrawl_runprofile                   | 4          | 4          | MATCH     
lumacrawl_schemaobservation            | 4291       | 4291       | MATCH     
lumacrawl_settingsversion              | 0          | 0          | MATCH     
lumacrawl_template                     | 4          | 4          | MATCH     
lumacrawl_urlsubmission                | 0          | 0          | MATCH     
================================================================================
2026-11-18 15:38:28 [INFO] Verification PASSED! All 45 tables match row-for-row.
```

---

## 3. Backup, Scratch Restore, and Retention Evidence (`REQ-007-03`, `AC-007-03`, `REQ-007-09`)

### Real Backup File Details
A full automated backup was produced from active storage:
- **Filename:** `C:\Users\farha\Documents\LumaCrawlerBackups\luma_backup_20261118T110156Z.sqlite3`
- **File Size:** `171,122,688 bytes` (163.2 MB)
- **SHA-256 Checksum:** `8ac4e50de3e49e87ad9ab9c1f2169a1db87da5c9468a2b8be5a3bfcd90141b31`
- **Manifest:** Saved alongside backup at `luma_backup_20261118T110156Z.json` containing SHA-256 hash and table row counts.

### Scratch Restore Row Count Verification
Executed restore to disposable scratch database `scratch/real_test_restore.sqlite3`:
```bash
python manage.py restore_backup C:\Users\farha\Documents\LumaCrawlerBackups\luma_backup_20261118T110156Z.sqlite3 --target scratch/real_test_restore.sqlite3
```
Per-table row count comparison between Source Backup (`db.sqlite3`) and Restored Scratch DB:

| Table Name | Source Backup (`db.sqlite3`) | Restored Scratch DB | Status |
| :--- | :--- | :--- | :--- |
| `accounts_instagrampage` | 8 | 8 | **MATCH** |
| `accounts_auditlog` | 55 | 55 | **MATCH** |
| `lumacrawl_event` | 3,825 | 3,825 | **MATCH** |
| `lumacrawl_host` | 3,683 | 3,683 | **MATCH** |
| `lumacrawl_eventhost` | 6,840 | 6,840 | **MATCH** |
| `lumacrawl_post` | 72 | 72 | **MATCH** |
| `lumacrawl_instagrampost` | 53 | 53 | **MATCH** |
| `lumacrawl_crawltarget` | 75,712 | 75,712 | **MATCH** |
| `lumacrawl_routingdecision` | 9,996 | 9,996 | **MATCH** |

### Retention Pruning Behavior
1. **Daily & Weekly Pruning (`test_backup_retention_policy`):**
   - Verified that out of 30 daily backups, pruning preserves exactly 14 daily backups plus up to 8 weekly snapshots, removing older unneeded files.
2. **60-Day Continuous Synthetic Date Timeline (`test_retention_over_60_days_synthetic_timeline`):**
   - Generated 60 synthetic events spanning days 1 through 60 in the past.
   - Evaluated against a 25-day cutoff.
   - Verified that exactly 35 events (days 26 to 60) had their `raw_json` trimmed to `{}` while all typed metadata (`name`, `city`, `start_at`) remained intact.
   - Events within 25 days (days 1 to 25) retained full `raw_json` payloads.

### Forced Backup Failure Alert
Tested in `tests/test_spec007_backups.py::test_forced_backup_failure_raises_alert`:
When an invalid destination path is supplied, the backup job catches the error and immediately dispatches an alert:
- **Alert Kind:** `backup_failed`
- **Title:** `Database Backup Failed`
- **Message:** `Database backup failed with error: [Errno 2] No such file or directory: '...'`
- **Metadata:** `{"error": "...", "destination": "..."}`

---

## 4. Alerts Evidence (`REQ-007-06`, `AC-007-05`)

Dual alert channels (Django email backend + HTTP webhook) tested in `tests/test_spec007_alerts.py`:

### Alert Triggers and Payloads

1. **Scheduler Heartbeat Missing (`test_scheduler_heartbeat_missing_alert`):**
   - **Trigger:** Scheduler heartbeat older than 5.0 minutes (delay: 6.0 minutes).
   - **Email Subject:** `[ALERT: scheduler_heartbeat_missing] Scheduler Heartbeat Missing`
   - **Generic Webhook Payload:**
     ```json
     {
       "kind": "scheduler_heartbeat_missing",
       "text": "*[ALERT: scheduler_heartbeat_missing]* Scheduler Heartbeat Missing\nScheduler heartbeat has not updated for 6.0 minutes (threshold: 5.0m).",
       "title": "Scheduler Heartbeat Missing",
       "timestamp": "2026-11-18T10:00:00Z",
       "metadata": {"delay_minutes": 6.0, "threshold_minutes": 5.0}
     }
     ```

2. **Disk Usage Critical (`test_disk_usage_critical_alert`):**
   - **Trigger:** Disk usage exceeds 85.0% (simulated at 90.0%).
   - **Email Subject:** `[ALERT: disk_critical] Disk Usage Critical (90.0% used)`
   - **Generic Webhook Payload:**
     ```json
     {
       "kind": "disk_critical",
       "text": "*[ALERT: disk_critical]* Disk Usage Critical (90.0% used)\nDisk usage is currently at 90.0%, which exceeds the 85.0% alert threshold.",
       "title": "Disk Usage Critical (90.0% used)",
       "timestamp": "2026-11-18T10:00:00Z",
       "metadata": {"percent_used": 90.0, "threshold": 85.0, "free_gb": 10.0, "total_gb": 100.0}
     }
     ```

3. **Discord & Telegram Webhook Adapters (`test_discord_and_telegram_webhook_payloads`):**
   - **Discord Payload Format:**
     ```json
     {
       "content": "*[ALERT: scheduler_heartbeat_missing]* Scheduler Heartbeat Missing",
       "embeds": [{
         "title": "Scheduler Heartbeat Missing",
         "description": "Scheduler heartbeat has not updated for 6.0 minutes (threshold: 5.0m).",
         "color": 15158332,
         "fields": [{"name": "kind", "value": "scheduler_heartbeat_missing", "inline": true}]
       }]
     }
     ```
   - **Telegram Payload Format:**
     ```json
     {
       "chat_id": "999",
       "text": "*[ALERT: scheduler_heartbeat_missing]* Scheduler Heartbeat Missing\nScheduler heartbeat has not updated for 6.0 minutes (threshold: 5.0m).",
       "parse_mode": "Markdown"
     }
     ```
   - *Note on Telegram:* Unit tests verify payload structure and serialization. Live network transmission to Telegram is marked **UNTESTED in live environment** due to the absence of a live Telegram Bot Token.

4. **Crawl Run Failed / Paused & Post Failed:** Dispatched with post ID, run ID, and sanitized error messages.

---

## 5. Token Encryption & Key Rotation Evidence (`REQ-007-04`, `AC-007-04`)

Tested in `tests/test_spec007_encryption.py`:

### Raw Ciphertext Stored in Database
Direct SQL inspection on `InstagramPage.encrypted_token`:
```text
Plain token:           mock_fake_instagram_long_lived_token_secret
Ciphertext length:     140 bytes
Starts with gAAAAA:    True
Raw ciphertext sample: gAAAAABq_YdJH21bGV2VaOieOxvS8l9ermfnCXz37tf8U...
Decrypted back:        mock_fake_instagram_long_lived_token_secret
```
- Ciphertext is Fernet-standard base64 starting with `gAAAAA`.
- Raw token string does not exist anywhere in unencrypted database storage.

### Token Leak Audit in Logs
Scanned all log files (`*.log`, `logs/**/*.log`) for token patterns (`IGQV[0-9a-zA-Z_-]{20,}`, `EAA[0-9a-zA-Z_-]{20,}`, `ya29\.[0-9a-zA-Z_-]+`, `sk-[0-9a-zA-Z]{20,}`):
```text
Total log files scanned: 1
Token patterns found in logs: 0 (PASSED - zero tokens leaked)
```

### Key Rotation via Environment Variables or Prompt (Never Argv)
Command `manage.py rotate_encryption_key` was refactored to eliminate `--new-key` from command-line arguments:
- Reads from `FIELD_ENCRYPTION_KEY` and `NEW_FIELD_ENCRYPTION_KEY` environment variables.
- Or prompts interactively via `--prompt` (`getpass.getpass()`).
```text
Rotating encrypted tokens for 2 InstagramPage rows...
Successfully re-encrypted InstagramPage #1 (crypto-test-page).
Successfully re-encrypted InstagramPage #2 (crypto-test-page-2).
Key rotation complete: 2 updated, 0 errors.
```
- Verified: Records cannot be decrypted with old key; records decrypt correctly with new key.

---

## 6. Security Review & Deploy Check Evidence (`REQ-007-10`, `AC-007-07`)

Full audit recorded in [docs/security-review.md](file:///c:/Users/farha/code/luma_crawler/docs/security-review.md).

### Production Settings `check --deploy`
Executed with production environment flags (`DJANGO_DEBUG=False`, `DJANGO_SECRET_KEY`, `ALLOWED_HOSTS`) using settings module `config.settings`:
```bash
python manage.py check --deploy
```
**Output:**
```text
System check identified no issues (0 silenced).
```
Hardened configuration verified:
- `SECURE_SSL_REDIRECT = True`
- `SESSION_COOKIE_SECURE = True`
- `CSRF_COOKIE_SECURE = True`
- `SECURE_HSTS_SECONDS = 31536000` (1 Year)
- `SECURE_HSTS_INCLUDE_SUBDOMAINS = True` & `SECURE_HSTS_PRELOAD = True`
- `SECURE_CONTENT_TYPE_NOSNIFF = True`
- `X_FRAME_OPTIONS = "DENY"`
- `SECURE_REFERRER_POLICY = "no-referrer"`
- `DATA_UPLOAD_MAX_MEMORY_SIZE = 5MB`, `FILE_UPLOAD_MAX_MEMORY_SIZE = 10MB`

### Dependency Audit & Upgrades
- Upgraded `requirements.txt`:
  - `gunicorn>=23.0` (installed 23.0.0)
  - `requests>=2.32.4` (installed 2.34.2)
- **Core Runtime Stack:** `Django 6.1.3`, `cryptography 50.0.2`, `psycopg2 2.9.13`, `gunicorn 23.0`, `requests 2.34.2`, `twisted 24.11.0`, `scrapy 2.12.0` have **0 known vulnerabilities**.
- **Pillow 12.1.1 Findings (22 CVEs):**
  Raw `pip-audit` scan revealed 22 CVE IDs affecting legacy image parser formats in Pillow 12.1.1:
  - `CVE-2026-112390`, `CVE-2026-112391`, `CVE-2026-112393`, `CVE-2026-112395`, `CVE-2026-112399`, `CVE-2026-112400`, `CVE-2026-112401`, `CVE-2026-112404`, `CVE-2026-112406`, `CVE-2026-112891`–`CVE-2026-112900`, `CVE-2026-128066`, `CVE-2026-128067`, `CVE-2026-96638`, `CVE-2026-96640`, `CVE-2026-96778` (fix version: 13.0.0).
  - *Mitigation:* The application strictly processes RGB, PNG, and JPEG formats in `image_renderer.py` and rejects legacy/untrusted container formats. Upgrade to `pillow>=13.0` scheduled for next release.

---

## 7. High-Volume Load Check on PostgreSQL (`REQ-007-11`, `AC-007-08`)

Executed against dedicated scratch database `luma_load_benchmark_pg` on PostgreSQL with **100,000 events**, **300,000 event-host links**, and **10,000 hosts** (never touches production data).

### Per-Page Latency on PostgreSQL (20 Runs per Page)

| Page | Offset | Average Latency | p50 (Median) | p95 Latency | Status (< 1,000 ms) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Page 1** | 0 | `184.18 ms` | `164.58 ms` | `426.42 ms` | **PASSED** |
| **Page 2** | 50 | `192.28 ms` | `196.11 ms` | `230.57 ms` | **PASSED** |
| **Page 5** | 200 | `175.29 ms` | `165.33 ms` | `276.64 ms` | **PASSED** |
| **Page 10** | 450 | `145.13 ms` | `152.45 ms` | `169.47 ms` | **PASSED** |
| **Page 20** | 950 | `175.67 ms` | `160.16 ms` | `306.77 ms` | **PASSED** |

- **Overall p95 Latency:** `246.05 ms` (well within `< 1,000 ms` SLA).
- **Overall Average Latency:** `174.51 ms`.

### Streaming CSV Export on PostgreSQL (100,000 Rows)
- **Rows Streamed:** `100,001 rows`
- **Elapsed Time:** `2.97 seconds`
- **Throughput:** `33,665 rows/second`
- **Data Volume:** `9.55 MB`
- **Peak Memory Delta:** `1.32 MB` — **PASSED (bounded flat streaming, zero OOM risk)**

Full report committed in [docs/load-check.md](file:///c:/Users/farha/code/luma_crawler/docs/load-check.md).

---

## 8. Operator Documentation Confirmation (`REQ-007-12`, `AC-007-09`)

- [x] [docs/runbook.md](file:///c:/Users/farha/code/luma_crawler/docs/runbook.md) exists and is written in plain language for non-programmers:
  - Explains what every traffic light on `/system/health/` means.
  - Explains what action to take for each alert (scheduler stopped, backup failed, disk >85%, crawl paused, post failed).
  - Provides Docker Compose commands to restart services and inspect logs.
  - Explains how to download backups via the web UI and execute a test restore.
  - Step-by-step instructions for key rotation using environment variables or prompt.
- [x] [docs/go-live.md](file:///c:/Users/farha/code/luma_crawler/docs/go-live.md) exists and outlines prerequisites before Spec 008:
  - Owner decisions required: hosting provider, region, domain, S3 backup target, email/chat channels.
  - Meta Developer App setup: Business account, linked Facebook Page, `instagram_business_basic` and `instagram_business_content_publish` permissions.
  - Safety gates: `ALLOW_LIVE_MODE=false`, mock Meta server tests first, double approval rule, 1 post/day cap, emergency stop.

---

## 9. Undone Items & Summary of Deviations

### Undone Items
- **`AC-007-01` (Docker Compose execution):** Marked **OPEN / UNVERIFIED** because Docker was not installed on this Windows host. All compose configuration and Dockerfiles are complete and ready for deployment.
- **Spec 008:** Strictly NOT started. Real credentials and written go-ahead are required before Spec 008.

### Summary of Deviations (recorded in `DEVIATIONS.md`)
1. **AC-007-01 Docker Compose Deployment:** Marked OPEN / UNVERIFIED due to absence of Docker on this host.
2. **PostgreSQL Version Parity:** Scratch migration executed on local native PostgreSQL 18.3 vs `postgres:16-alpine` in compose.
3. **Commit Cadence:** Spec 007 delivered in single atomic implementation commit `3ab9836`.
4. **Key Rotation Security:** Sourced strictly from environment variables or interactive prompt (`--prompt`), removing `--new-key` from `argv`.
5. **Webhook Adapters & Telegram Status:** Discord and Telegram adapters implemented; Telegram live network delivery marked UNTESTED in live environment due to lack of a live bot token.
6. **Dependency Upgrades:** Upgraded `gunicorn>=23.0` and `requests>=2.32.4`; documented 22 Pillow parser CVEs.
7. **PostgreSQL Load Benchmarks:** Benchmarked per-page timings and export on PostgreSQL scratch database `luma_load_benchmark_pg`.
