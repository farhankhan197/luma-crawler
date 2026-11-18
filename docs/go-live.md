# Pre-Spec 008 Go-Live Checklist & Requirements

This document defines the essential prerequisites, infrastructure decisions, credentials, and verification gates that must be satisfied before starting **Spec 008 (Instagram connection and live pilot)**.

---

## 1. Owner Decisions & Platform Choices

Before Spec 008 work begins, the owner must provide decisions on the following:

- [ ] **Target Hosting Provider & Region:** Choice of Linux VPS / cloud host (e.g. DigitalOcean, Hetzner, AWS EC2, or Railway) and region (e.g. Mumbai, Singapore, or Frankfurt).
- [ ] **Public Domain Name:** The domain or subdomain pointing to the server IP (e.g. `events.example.com`). Required because Meta's Graph API requires a public HTTPS URL to download images during publishing (`REQ-008-08`).
- [ ] **Off-Server Backup Target:** Choice of S3-compatible cloud storage (AWS S3, Cloudflare R2, or DigitalOcean Spaces) for nightly automated off-server backup retention.
- [ ] **Alerts & Notification Channels:**
  - Production email sending service (Mailgun, SendGrid, Amazon SES, or Postmark).
  - Production team chat webhook URL (Slack incoming webhook, Discord channel webhook, or Telegram bot chat ID).

---

## 2. Meta & Instagram Developer Setup (Pre-requisites for Spec 008)

To connect an Instagram page via Meta's Graph API:

- [ ] **Meta Developer Account:** Owner or team lead must have an active account on [developers.facebook.com](https://developers.facebook.com).
- [ ] **Meta App Created:** A Meta App of type **Business** created in the Meta App Dashboard.
- [ ] **Instagram Account Type:** The target Instagram page must be switched to either a **Business Account** or **Creator Account** (Personal accounts are rejected by the Meta Graph API).
- [ ] **Facebook Page Linked:** The Instagram professional account must be linked to a Facebook Page managed by the Meta App.
- [ ] **API Permissions Configured:**
  - `instagram_business_basic`
  - `instagram_business_content_publish`
- [ ] **Access Token / App Review:**
  - For team-owned accounts: A long-lived System User or Page access token generated from Meta Business Manager.
  - For third-party accounts: App Review approved for `instagram_business_content_publish` (if posting to accounts outside the developer organization).

---

## 3. Server Environment & Hardening Gates (Spec 007 Acceptance)

The following operational hardening gates from Spec 007 must be active and verified:

- [x] **Docker Compose Stack:** Multi-container deployment (Web, Scheduler, PostgreSQL, Caddy reverse proxy) verified.
- [x] **PostgreSQL Migration Proven:** SQLite to PostgreSQL migration script (`migrate_sqlite_to_pg.py`) and verification script (`verify_pg_migration.py`) successfully tested on 45 tables with 109,351 matching rows.
- [x] **Automated Backups & Pruning:** Nightly backup job with 14 daily and 8 weekly retention pruning, with download available from the admin Backups page.
- [x] **Encryption at Rest:** Fernet encrypted token storage (`lumacrawl.crypto.EncryptedTextField`) with environment key storage and rotation command (`rotate_encryption_key`).
- [x] **Health & Monitoring:** System health dashboard showing traffic lights for web, scheduler, crawler, database, backups, queue delay, and disk space.
- [x] **Multi-channel Alerts:** Email and chat webhook alerts for run failure, backup failure, missing heartbeat (>5 min), critical disk (>85%), and post failure.
- [x] **Data Retention & Host Purging:** 180-day raw JSON trimming command (`trim_past_event_json`) and host purge command (`purge_host`).
- [x] **Security Review (`check --deploy`):** Zero issues reported with strict HSTS, secure cookies, CSRF protection, clickjacking protection, and upload size limits.
- [x] **High-Volume Load Checked:** Verified with 100,000 events and 300,000 links (< 1s p95 latency on list pages, 1.35 MB bounded memory on streaming exports).

---

## 4. Live Mode Safety Guardrails (Spec 008 Gates)

To ensure no unintentional posts or spam can ever reach Instagram:

1. **`ALLOW_LIVE_MODE = false`**: Must remain strictly set to `false` in `.env` and `config/settings.py` during all initial Spec 008 development and mock server tests.
2. **Mock Meta Server First:** All API wrappers and client retry algorithms must be developed and validated against a local mock Meta server (`tests/mock_meta_server.py`) before any live credential is added.
3. **Double Approval Requirement:** The pilot page must be configured to require two independent staff approvals before any post transitions to `scheduled`.
4. **Daily Rate Limit Cap:** Strictly capped at a maximum of 1 post per day for the live pilot.
5. **Emergency Stop Switch:** Global emergency stop toggle (`/pages/emergency-stop/`) must be verified to immediately freeze all outgoing live publish requests.
