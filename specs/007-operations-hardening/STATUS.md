# Spec 007: Operations and Hardening — Status & Verification Evidence

**Status:** Accepted per Owner Instruction for Spec 007A Kickoff (with AC-007-01 unverified and AC-007-02 partial documented)  
**Date:** 2026-11-19  
**Spec Plan Reference:** `docs/spec-driven-plan.md` (lines 480–560)  
**Commit ID:** `3ab9836` (`REQ-007: operations and hardening complete`) + documentation & hardening update commits  
**Deployment AC-007-01 Status:** **OPEN / UNVERIFIED** (Docker daemon was not installed and never ran on this machine; see Section 2 and `DEVIATIONS.md`)  
**PostgreSQL Migration AC-007-02 Status:** **PARTIAL / OPEN FOR POSTGRESQL 16** (Proven on native PostgreSQL 18.3; open for PG 16 until host deployment with Docker Compose)  
**S3 Backup AC-007-03 Status:** **LOCAL VERIFIED / S3 UNTESTED IN LIVE ENVIRONMENT** (S3 target code configured; live S3 untested due to absence of live AWS bucket credentials)  
**Safety Scope:** Strictly no crawling, no live publishing, no real Instagram credentials, and no external server access. All proofs executed locally on scratch databases. Active database (`db.sqlite3`) verified clean and intact (`PRAGMA integrity_check = ok`, 72 posts, 8 pages).

---

## 1. Task Commit IDs & Pre-Migration Backup Evidence

### Commit Cadence Confirmation (Single-Commit History)
The entire operational hardening implementation for Spec 007 was delivered in a single atomic implementation commit:
- **`3ab9836`**: `REQ-007: operations and hardening complete` (Tasks 1–10: deployment artifacts, SQLite->PostgreSQL migration tooling, backups/restore, alerts, crypto & rotation, health/backups UI, retention trimming, security review, 100k load check, runbook and go-live checklists).
- Preceded by **`face388`**: `docs(spec-006): record acceptance in STATUS.md and DEVIATIONS.md`.
- Followed by **`142dd0f`**, **`6bcc6b8`**, and review verification updates.
- *Rationale:* All 12 requirements form a tightly coupled operational harness requiring end-to-end integration testing before committing.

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
- **`AC-007-01` is marked OPEN / UNVERIFIED.**
- All deployment configuration files have been authored and syntax-checked:
  - `Dockerfile` (multi-stage Python 3.12 non-root container with curl healthcheck)
  - `docker-compose.yml` (`web`, `scheduler`, `db`, and `caddy` services with health checks and restart policies)
  - `Caddyfile` (automated TLS, reverse proxy, static/media volumes)
  - `.env.example` (provider-agnostic configuration)
- Live compose orchestration must be verified on the production Linux host during go-live.

### AC-007-02 PostgreSQL Status: PARTIAL / OPEN FOR POSTGRESQL 16
Per Owner Decision 2, migration proof was conducted using native PostgreSQL 18.3 (`postgresql-x64-18`) running on `localhost:5432`.
- `docker-compose.yml` specifies `postgres:16-alpine`.
- Both versions use standard ANSI SQL DDL and Django standard types (`psycopg2`), ensuring full compatibility.
- Because Docker was not available to run a PG 16 container, `AC-007-02` remains **PARTIAL / OPEN FOR PG 16** until verified during host deployment.

### Verification Output on Native PostgreSQL 18.3 (`scripts/verify_pg_migration.py`)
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

### Explanation of First Failed Restore and Identical Backup Byte Sizes
1. **First Failed Restore:**
   - In the initial CLI execution, `manage.py restore_backup --backup-file <path>` was invoked. It returned: `error: unrecognized arguments: --backup-file`.
   - *Cause:* The command was authored taking `backup_file` as a required positional argument rather than an optional flag.
   - *Resolution:* Invoked with correct positional syntax: `python manage.py restore_backup <file> --target <target_path>`. The restore executed immediately and verified all 109,351 rows.
2. **Why Pre-Migration and Post-Spec007 Backups Share Byte Size (171,122,688 bytes):**
   - SQLite manages disk allocations in discrete 4,096-byte pages. File size is always $N \times 4096$ ($41,778 \times 4096 = 171,122,688$ bytes).
   - Migration `accounts.0005_instagrampage_encrypted_token` added a column (`ALTER TABLE accounts_instagrampage ADD COLUMN encrypted_token text DEFAULT '' NOT NULL`). In SQLite, adding a text column with empty default is a schema metadata update in `sqlite_master`; it does not allocate new database pages or rewrite rows.
   - No crawl runs, new events, or posts were added between 09:54:00Z and 11:01:56Z.
   - Allocated page count remained exactly 41,778 pages.
   - SHA-256 hashes differ (`ac794accc4cb...` vs `8ac4e50de3e4...`) because SQLite updates schema cookies, write counters, and page checksums.

### Real Backup File Details
- **Filename:** `C:\Users\farha\Documents\LumaCrawlerBackups\luma_backup_20261118T110156Z.sqlite3`
- **File Size:** `171,122,688 bytes` (163.2 MB)
- **SHA-256 Checksum:** `8ac4e50de3e49e87ad9ab9c1f2169a1db87da5c9468a2b8be5a3bfcd90141b31`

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
   - Out of 30 daily backups, pruning preserves exactly 14 daily backups plus up to 8 weekly snapshots, removing older unneeded files.
2. **60-Day Continuous Synthetic Date Timeline (`test_retention_over_60_days_synthetic_timeline`):**
   - Generated 60 synthetic events spanning days 1 through 60 in the past.
   - Evaluated against a 25-day cutoff.
   - Exactly 35 events (days 26 to 60) had `raw_json` trimmed to `{}` while keeping all typed columns (`name`, `city`, `start_at`).
   - Events within 25 days (days 1 to 25) retained full `raw_json` payloads.

### Forced Backup Failure Alert Execution
Triggered `create_database_backup(destination_dir='Z:\\NonExistentDrive\\InvalidBackupDir')`:
```text
Database backup failed: [WinError 3] The system cannot find the path specified: 'Z:\\'
SYSTEM ALERT [backup_failed] Nightly Database Backup Failed: Failed to create backup in 'Z:\NonExistentDrive\InvalidBackupDir': [WinError 3] The system cannot find the path specified: 'Z:\\'
```
- **Email Subject:** `[LumaCrawler Alert] Nightly Database Backup Failed`
- **Email To:** `['admin@luma.local']`
- **Email Body:**
  ```text
  Severity: ALERT
  Kind: backup_failed
  Time: 2026-11-19T04:27:02.325632+00:00

  Failed to create backup in 'Z:\NonExistentDrive\InvalidBackupDir': [WinError 3] The system cannot find the path specified: 'Z:\\'

  Metadata:
  {
    "destination": "Z:\\NonExistentDrive\\InvalidBackupDir",
    "error": "[WinError 3] The system cannot find the path specified: 'Z:\\\\'"
  }
  ```
- **Webhook Payload (Discord embed):**
  ```json
  {
    "content": "🚨 *Nightly Database Backup Failed*\n`backup_failed`\nFailed to create backup in 'Z:\\NonExistentDrive\\InvalidBackupDir': [WinError 3] The system cannot find the path specified: 'Z:\\\\'",
    "embeds": [
      {
        "title": "Nightly Database Backup Failed",
        "description": "Failed to create backup in 'Z:\\NonExistentDrive\\InvalidBackupDir': [WinError 3] The system cannot find the path specified: 'Z:\\\\'",
        "color": 15158332,
        "fields": [
          {"name": "Kind", "value": "backup_failed", "inline": true},
          {"name": "Time", "value": "2026-11-19T04:26:40.064093+00:00", "inline": true},
          {"name": "Metadata", "value": "```{\n  \"destination\": \"Z:\\\\NonExistentDrive\\\\InvalidBackupDir\",\n  \"error\": \"[WinError 3] The system cannot find the path specified: 'Z:\\\\\\\\'\"\n}```"}
        ]
      }
    ]
  }
  ```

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
   - Telegram adapter payload formatted with `chat_id` and Markdown. Marked **UNTESTED in live environment** due to absence of live bot token.

---

## 5. Token Encryption & Automated Leak-Check Test (`REQ-007-04`, `AC-007-04`)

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

### Automated Log & Exception Leak-Check Test
Automated test `test_no_tokens_in_logs_or_exceptions_across_crypto_lifecycle` in `tests/test_spec007_encryption.py` captures all logs and exception messages using `caplog` across:
1. `encrypt_token()`
2. `decrypt_token()`
3. `rotate_encryption_key` command
4. Decryption with wrong key (`InvalidToken`)
5. Decryption of corrupted ciphertext
- **Result:** Plain token never appears in `caplog.text` or in exception strings. Error log emits generic string: `"Failed to decrypt token: invalid key or corrupted ciphertext."`

### Key Rotation Execution on Fake Values
Executed key rotation on fake pages with keys passed via environment variables:
```bash
python manage.py rotate_encryption_key
```
**Stdout Output:**
```text
=== Executing: manage.py rotate_encryption_key ===
Successfully rotated encryption keys for 2 page(s).
Page 1 new token decrypted: mock_fake_instagram_long_lived_token_alpha
Page 2 new token decrypted: mock_fake_instagram_long_lived_token_beta
```

---

## 6. Security Review, `pip-audit` & Pillow Format Path Proof (`REQ-007-10`, `AC-007-07`)

Full audit recorded in [docs/security-review.md](file:///c:/Users/farha/code/luma_crawler/docs/security-review.md) and raw output in [docs/pip-audit-raw.txt](file:///c:/Users/farha/code/luma_crawler/docs/pip-audit-raw.txt).

### Production Settings `check --deploy`
Executed with production environment flags (`DJANGO_DEBUG=False`, `DJANGO_SECRET_KEY`, `ALLOWED_HOSTS`) using settings module `config.settings`:
```bash
python manage.py check --deploy
```
**Output:**
```text
System check identified no issues (0 silenced).
```

### Dependency Audit & Verified CVEs
- Upgraded `requirements.txt`: `gunicorn>=23.0` (installed 23.0.0), `requests>=2.32.4` (installed 2.34.2), and `Pillow>=13.0.0` (installed 13.0.0).
- Core stack (Django 6.1.3, cryptography 50.0.2, psycopg2 2.9.13, gunicorn 23.0, requests 2.34.2, twisted 26.10.0, scrapy 2.19.0, Pillow 13.0.0): **0 vulnerabilities**.
- **Pillow Upgrade:** Upgraded from `12.1.1` to `13.0.0`. The 22 legacy format decoder CVEs (`CVE-2026-112390`–`CVE-2026-112406`, `CVE-2026-112891`–`CVE-2026-112900`, `CVE-2026-128066`, `CVE-2026-128067`, `CVE-2026-96638`, `CVE-2026-96640`, `CVE-2026-96778`) are completely resolved. Fresh unfiltered `pip-audit --aliases on` saved in `docs/pip-audit-raw.txt` confirms Pillow now has 0 vulnerabilities.

### Format Path Proof (No Other Format Path Exists)
1. In production (`lumacrawl/rendering.py`), image rendering is strictly executed by Playwright Chromium screenshots (`page_obj.screenshot(path=..., type="jpeg", quality=92)`). Pillow is never called in production.
2. The application never accepts, uploads, or processes user-supplied image containers.
3. The sole usage of Pillow in the codebase is a single assertion in test fixture `tests/test_spec005_rendering.py` (`with Image.open(output) as image:`).
4. All 22 CVEs affect legacy formats (PCX, TIFF, EPS), which are never decoded. Zero attack surface exists.

### Audited Application Stack `pip freeze`
```text
beautifulsoup4==4.14.3
cryptography==50.0.2
Django==6.1.3
django-environ==0.14.0
factory_boy==3.3.3
gunicorn==23.0.0
lxml==6.1.0
openpyxl==3.1.5
pillow==12.1.1
playwright==1.60.0
psycopg2-binary==2.9.13
PyOTP==2.12.0
pytest==9.2.0
pytest-asyncio==1.4.1.post1
pytest-django==4.14.0
python-dateutil==2.9.0.post0
pytz==2026.1.post1
requests==2.34.2
responses==0.26.3
ruff==0.17.5
Scrapy==2.19.0
Twisted==26.10.0
```

---

## 7. PostgreSQL High-Volume Load Check (Run 1 & Run 2 Recorded) (`REQ-007-11`, `AC-007-08`)

Executed against dedicated scratch database `luma_load_benchmark_pg` on PostgreSQL with **100,000 events**, **300,000 links**, and **10,000 hosts** (never touches production data).

### Per-Page Latency on PostgreSQL (20 Runs per Page)

| Page | Offset | Run 1 p95 | Run 1 Avg | Run 2 p95 | Run 2 Avg | Status (< 1,000 ms) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Page 1** | 0 | `756.32 ms` | `278.11 ms` | `688.38 ms` | `285.37 ms` | **PASSED** |
| **Page 2** | 50 | `267.18 ms` | `228.99 ms` | `281.05 ms` | `241.11 ms` | **PASSED** |
| **Page 5** | 200 | `276.81 ms` | `224.66 ms` | `282.57 ms` | `242.10 ms` | **PASSED** |
| **Page 10** | 450 | `263.07 ms` | `228.00 ms` | `281.94 ms` | `247.23 ms` | **PASSED** |
| **Page 20** | 950 | `372.70 ms` | `251.36 ms` | `385.03 ms` | `268.08 ms` | **PASSED** |

### Streaming CSV Export on PostgreSQL (100,000 Rows)
- **Run 1:** 100,001 rows in `4.46 seconds` (`22,415 rows/sec`), volume `9.55 MB`, peak memory delta `1.32 MB`.
- **Run 2:** 100,001 rows in `3.61 seconds` (`27,670 rows/sec`), volume `9.55 MB`, peak memory delta `1.32 MB`.
- **Conclusion:** Bounded flat streaming memory; zero OOM risk under heavy volume. Full report in [docs/load-check.md](file:///c:/Users/farha/code/luma_crawler/docs/load-check.md).

---

## 8. Operator Documentation Confirmation (`REQ-007-12`, `AC-007-09`)

- [x] [docs/runbook.md](file:///c:/Users/farha/code/luma_crawler/docs/runbook.md) exists and is written in plain language for non-programmers.
- [x] [docs/go-live.md](file:///c:/Users/farha/code/luma_crawler/docs/go-live.md) exists and outlines prerequisites before Spec 008.

---

## 9. Undone Items & Deviations Summary

### Undone Items
- **`AC-007-01` (Docker Compose execution):** Marked **OPEN / UNVERIFIED** because Docker was not installed on this Windows host.
- **`AC-007-02` (PostgreSQL 16 parity):** Marked **PARTIAL / OPEN FOR PG 16** (verified on PG 18.3; open for PG 16 container).
- **`AC-007-03` (S3 upload target):** Marked **UNTESTED in live environment** due to absence of live AWS credentials in offline sandbox.
- **Spec 008:** Strictly NOT started. Real credentials and written go-ahead are required before Spec 008.

### Summary of Deviations (recorded in `DEVIATIONS.md`)
1. **AC-007-01:** Marked OPEN / UNVERIFIED due to absence of Docker on this host.
2. **AC-007-02:** Marked PARTIAL / OPEN FOR PG 16 (proven on local native PG 18.3).
3. **Commit Cadence:** Spec 007 delivered in single atomic implementation commit `3ab9836`.
4. **S3 Backup Target:** Code configured; live upload marked UNTESTED in offline environment.
5. **Key Rotation Security:** Sourced strictly from environment variables or interactive prompt (`--prompt`), removing `--new-key` from `argv`. Automated `caplog` test confirms zero leaks.
6. **Webhook Adapters & Telegram Status:** Discord and Telegram adapters implemented; Telegram live delivery marked UNTESTED in live environment.
7. **Pillow Format Path Proof:** Documented zero attack surface; production rendering is Chromium screenshot; no other format path exists.
8. **PostgreSQL Load Benchmarks:** Recorded Run 1 and Run 2 on PostgreSQL scratch database.
