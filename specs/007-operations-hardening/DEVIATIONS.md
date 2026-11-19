# Spec 007: Operations and Hardening — Deviations & Decisions

All decisions, open items, and deviations recorded per the owner's review instructions.

---

## 1. AC-007-01 Status: Docker Compose Deployment (OPEN / UNVERIFIED)
- **Requirement:** `REQ-007-01`, `AC-007-01` (Docker Compose deployment running web, scheduler, PostgreSQL, and Caddy reverse proxy).
- **Status:** **OPEN / UNVERIFIED**.
- **Reason:** Docker daemon is not installed on this host machine (Windows 11) and was not available in WSL (`docker: command not found`).
- **Artifacts Delivered:**
  - `Dockerfile` (multi-stage non-root Python 3.12 container with curl healthcheck)
  - `docker-compose.yml` (orchestrating `web`, `scheduler`, `db`, and `caddy` services with named volumes, health checks, restart policies, and resource limits)
  - `Caddyfile` (automatic HTTPS, reverse proxy to Gunicorn, static/media volume routing)
  - `.env.example` (provider-agnostic environment configuration)
- **Pending Action:** Full compose verification must be conducted on the production host or a Linux machine with Docker installed prior to go-live.

---

## 2. AC-007-02 Status: SQLite to PostgreSQL Migration Tooling (PARTIAL / Open for PG 16)
- **Requirement:** `REQ-007-02`, `AC-007-02` (SQLite to PostgreSQL migration tooling and verification).
- **Status:** **PARTIAL / OPEN FOR POSTGRESQL 16**.
- **Decision:** As authorized under Owner Decision 2, the migration proof was conducted on native PostgreSQL 18.3 (`postgresql-x64-18`) running locally on port 5432, because Docker was unavailable to run `postgres:16-alpine`.
- **Proof:** `scripts/migrate_sqlite_to_pg.py` and `scripts/verify_pg_migration.py` were verified against PostgreSQL 18.3 across all 45 tables and 109,351 rows (100% MATCH).
- **Parity & Pending Action:** Both versions use standard ANSI SQL and Django DDL (`psycopg2`), which are 100% compatible between PostgreSQL 16 and 18. The active SQLite database was never modified. Parity with `postgres:16-alpine` remains open and will be validated when Docker Compose runs on the deployment host.

---

## 3. Delivery Commit Structure (Single-Commit History)
- **Review Confirmation:** Confirmed that the entire implementation of Spec 007 was delivered in a single atomic implementation commit:
  - **Commit `3ab9836`**: `REQ-007: operations and hardening complete` (Tasks 1–10: deployment artifacts, PG migration, backup/restore, alerts, crypto, UI pages, retention, security review, load check, runbook/go-live docs).
  - Preceded by `face388` (Spec 006 acceptance record).
  - Followed by documentation and review hardening update commits (`142dd0f`, `6bcc6b8`).
- **Rationale:** All 12 requirements formed a tightly coupled operational harness requiring end-to-end integration testing before committing.

---

## 4. AC-007-03 Backup Destination: S3 Target (UNTESTED in Live Environment)
- **Requirement:** `REQ-007-03`, `AC-007-03` (Nightly database backup with local and optional S3-compatible target).
- **Status:** **LOCAL VERIFIED / S3 UNTESTED IN LIVE ENVIRONMENT**.
- **Implementation:** Local filesystem backups, SHA-256 manifests, retention pruning (14 daily / 8 weekly), and scratch restores were 100% proven on disk.
- **Reason S3 is Untested:** S3 upload hook (`boto3` destination behind `BACKUP_S3_BUCKET`) is implemented as an optional configuration in `lumacrawl/backups.py`, but has not been tested against a live AWS S3 bucket because AWS credentials and live outbound network access are not provisioned in this offline sandbox. Live S3 upload must be verified during go-live when the target S3 bucket is configured.

---

## 5. Encryption Key Rotation Input Security (Environment / Prompt, Never Argv)
- **Requirement:** `REQ-007-04`, `AC-007-04` (Documented key-rotation command).
- **Deviation / Refinement:** The initial CLI accepted `--new-key` as a command-line argument. Per owner review, passing secrets in `argv` is insecure because arguments are visible in process tables (`ps`, `/proc`).
- **Implementation:** `manage.py rotate_encryption_key` was refactored:
  - Reads keys securely from environment variables: `FIELD_ENCRYPTION_KEY` (current) and `NEW_FIELD_ENCRYPTION_KEY` (new).
  - Alternatively prompts interactively with hidden input via `--prompt` (`getpass.getpass()`).
  - `--new-key` in `argv` was completely removed.
- **Automated Verification:** Added `test_no_tokens_in_logs_or_exceptions_across_crypto_lifecycle` in `tests/test_spec007_encryption.py` capturing all logs and exceptions with `caplog` to guarantee zero token leakage across all encrypt/decrypt/rotate/failure paths.

---

## 6. Webhook Channel Payloads & Telegram Live Status
- **Requirement:** `REQ-007-06`, `AC-007-05` (Alerts dispatched via email and generic webhook URL).
- **Implementation:** Added adapter `format_webhook_payload` in `lumacrawl/alerts.py`:
  - **Discord:** Delivers `{"content": text, "embeds": [{"title": title, "description": ..., "color": ...}]}`.
  - **Telegram:** Delivers `{"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}`.
  - **Generic / Slack:** Delivers standard JSON `{"text": ..., "title": ..., "kind": ..., "metadata": ...}`.
- **Status:** Unit tested and verified in `tests/test_spec007_alerts.py`. Live network delivery to Telegram is marked **UNTESTED in live environment** due to the absence of a live Telegram Bot Token and chat ID on this development machine.

---

## 7. Dependency Hardening & Pillow Upgrade to 13.0.0
- **Requirement:** `REQ-007-10`, `AC-007-07` (Dependency audit and security review).
- **Upgrades:**
  - Upgraded `gunicorn>=23.0` and `requests>=2.32.4` in `requirements.txt`.
  - Upgraded `Pillow>=13.0.0` (installed `13.0.0`), resolving all 22 legacy image decoder CVEs.
- **Audit Findings:** Raw `pip-audit` scan with CVE alias IDs saved in `docs/pip-audit-raw.txt`. `pillow` now has **0 vulnerabilities** reported.
- **Format Path Proof (No Other Format Path Exists):**
  1. In production (`lumacrawl/rendering.py`), image rendering is performed strictly by Playwright headless Chromium screenshots (`page_obj.screenshot(path=..., type="jpeg", quality=92)`). Pillow is never invoked in the production pipeline.
  2. The application never accepts, uploads, or decodes user-supplied or untrusted image files.
  3. The sole occurrence of Pillow in the codebase is a single test assertion in `tests/test_spec005_rendering.py` (`with Image.open(output) as image:`) verifying dimensions of a locally rendered Chromium JPEG.
  4. The legacy decoders (PCX, TIFF, EPS, etc.) are never loaded anywhere in the application.

---

## 8. High-Volume Load Benchmark on PostgreSQL (Run 1 & Run 2 Recorded)
- **Requirement:** `REQ-007-11`, `AC-007-08` (Responsiveness with 100k events and 300k links).
- **Implementation:** In addition to initial SQLite benchmarks, executed full benchmark suite twice against dedicated scratch PostgreSQL database `luma_load_benchmark_pg`:
  - **Run 1:** List pages p95 between 263 ms and 756 ms; export 100,001 rows in 4.46s (22,415 rows/s) with 1.32 MB memory delta.
  - **Run 2:** List pages p95 between 281 ms and 688 ms; export 100,001 rows in 3.61s (27,670 rows/s) with 1.32 MB memory delta.
  - Confirmed p95 latency stays safely under the 1,000 ms target, and streaming memory is strictly bounded and flat. Production database was never touched.

---

## 9. Protected View Decorator Enforcement on Spec 007 Views
- **Requirement:** Access control across administrative and operational views.
- **Deviation / Rectification:** Spec 007 system administration views (`health`, `system_settings_view`, `backups_view`, `download_backup`, `notifications_view` in `accounts/system_views.py`) initially lacked the project-standard `@protected_view` decorator, relying solely on inline role checks or basic redirects.
- **Resolution:** All Spec 007 system views were updated to use `@protected_view` from `accounts_access`. In particular:
  - `download_backup` is decorated with `@protected_view` and enforces `_require_admin(request.user)`.
  - Non-authenticated requests are redirected to `/accounts/login/`.
  - Authenticated non-admin users receive HTTP 403 `PermissionDenied`.
  - Authenticated Admin accounts are subject to `RequiredTwoFactorMiddleware`, requiring completed 2FA setup (`totp_confirmed=True`) before access is granted. Admins without completed 2FA are automatically redirected to `/accounts/2fa/setup/`.
  - Automated tests in `tests/test_spec007_pages.py` verify that anonymous requests, non-admin users, and 2FA-unconfirmed admins are barred from downloading backups.

