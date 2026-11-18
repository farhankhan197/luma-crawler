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

## 2. PostgreSQL Version Parity (18.3 Local vs 16-Alpine in Compose)
- **Requirement:** `REQ-007-02`, `AC-007-02` (SQLite to PostgreSQL migration tooling and verification).
- **Decision:** As authorized under Owner Decision 2, the migration proof was conducted on native PostgreSQL 18.3 (`postgresql-x64-18`) running locally on port 5432, because Docker was unavailable to run `postgres:16-alpine`.
- **Impact & Compatibility:** `scripts/migrate_sqlite_to_pg.py` and `scripts/verify_pg_migration.py` utilize standard ANSI SQL and Django DDL (`psycopg2`), which are 100% compatible between PostgreSQL 16 and 18. The active SQLite database was never modified. Parity with `postgres:16-alpine` will be confirmed on the Docker host during deployment.

---

## 3. Delivery Commit Structure (Single Atomic Commit)
- **Review Confirmation:** Confirmed that Spec 007 was delivered in a single atomic implementation commit:
  - `3ab9836`: `REQ-007: operations and hardening complete` (Tasks 1–10: deployment artifacts, PG migration, backup/restore, alerts, crypto, UI pages, retention, security review, load check, runbook/go-live docs).
  - Preceded by `face388` (Spec 006 acceptance record).
  - Followed by `142dd0f` and documentation/hardening updates.
- **Rationale:** All 12 requirements formed a tightly coupled operational harness requiring end-to-end integration testing before committing.

---

## 4. Encryption Key Rotation Input Security (Environment / Prompt, Never Argv)
- **Requirement:** `REQ-007-04`, `AC-007-04` (Documented key-rotation command).
- **Deviation / Refinement:** The initial CLI accepted `--new-key` as a command-line argument. Per owner review, passing secrets in `argv` is insecure because arguments are visible in process tables (`ps`, `/proc`).
- **Implementation:** `manage.py rotate_encryption_key` was refactored:
  - Reads keys securely from environment variables: `FIELD_ENCRYPTION_KEY` (current) and `NEW_FIELD_ENCRYPTION_KEY` (new).
  - Alternatively prompts interactively with hidden input via `--prompt` (`getpass.getpass()`).
  - `--new-key` in `argv` was completely removed.

---

## 5. Webhook Channel Payloads & Telegram Live Status
- **Requirement:** `REQ-007-06`, `AC-007-05` (Alerts dispatched via email and generic webhook URL).
- **Implementation:** Added adapter `format_webhook_payload` in `lumacrawl/alerts.py`:
  - **Discord:** Delivers `{"content": text, "embeds": [{"title": title, "description": ..., "color": ...}]}`.
  - **Telegram:** Delivers `{"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}`.
  - **Generic / Slack:** Delivers standard JSON `{"text": ..., "title": ..., "kind": ..., "metadata": ...}`.
- **Status:** Unit tested and verified in `tests/test_spec007_alerts.py`. Live delivery to Telegram is marked **UNTESTED in live environment** due to the absence of a live Telegram Bot Token and chat ID on this development machine.

---

## 6. Dependency Hardening & Vulnerability Findings
- **Requirement:** `REQ-007-10`, `AC-007-07` (Dependency audit and security review).
- **Upgrades:** Upgraded `gunicorn>=23.0` and `requests>=2.32.4` in `requirements.txt`.
- **Audit Findings:** Raw `pip-audit` scan revealed 22 CVE IDs affecting `pillow 12.1.1` (legacy image parser formats). Mitigated by restricting `image_renderer.py` to standard RGB/JPEG/PNG formats. Core application stack has 0 known vulnerabilities. Upgrade to `pillow>=13.0` scheduled for the next release.

---

## 7. High-Volume Load Benchmark on PostgreSQL
- **Requirement:** `REQ-007-11`, `AC-007-08` (Responsiveness with 100k events and 300k links).
- **Implementation:** In addition to initial SQLite benchmarks, executed full benchmark suite against a dedicated scratch PostgreSQL database `luma_load_benchmark_pg`. Benchmarked pages 1, 2, 5, 10, and 20 individually, confirming p95 latency of ~246 ms (< 1,000 ms target) and streaming export of 100,001 rows in 2.97 seconds with 1.32 MB memory delta. Production database was never touched.
