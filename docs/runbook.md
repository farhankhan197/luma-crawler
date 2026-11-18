# Luma Platform — Operator Runbook

Welcome to the operations guide for the Luma Crawler and Instagram Publishing Platform.  
This runbook is written in plain language so that anyone on the team can keep the system healthy, respond to alerts, restart services, and manage backups without needing to write code.

---

## 1. Quick Reference: Where Things Are

| Item | Location / Command | Purpose |
| :--- | :--- | :--- |
| **Web Dashboard** | `https://<YOUR_DOMAIN>/` | Main management console for events, hosts, posts, and approvals. |
| **System Health** | `https://<YOUR_DOMAIN>/system/health/` | Live status of all 8 core services with traffic lights (Green / Yellow / Red). |
| **Backups Page** | `https://<YOUR_DOMAIN>/system/backups/` | List and download database backup archives directly in your browser. |
| **System Settings** | `https://<YOUR_DOMAIN>/system/settings/` | View active thresholds, email alert addresses, and masked configuration keys. |
| **Notifications** | `https://<YOUR_DOMAIN>/notifications/` | View recent system alerts and automated warning messages. |

---

## 2. Understanding System Health (Traffic Lights)

Visit the **System Health** page (`/system/health/`). Each component displays a colored indicator:

- 🟢 **Green (Healthy):** Everything is operating normally. No action required.
- 🟡 **Yellow (Warning):** Component is operational but requires attention soon (e.g. disk space above 70%, or a scheduled run is pending).
- 🔴 **Red (Critical Issue):** Component requires immediate attention (e.g. scheduler has stopped, disk space is over 85%, or a backup failed).

### Health Checks Monitored:
1. **Web App:** Answers requests and connects to the database.
2. **Scheduler:** Checks that the background job processor has reported a heartbeat within the last 5 minutes.
3. **Crawler Activity:** Confirms the latest crawl completed cleanly without an unhandled crash.
4. **Database:** Confirms the database is responsive and shows current database storage size.
5. **Nightly Backup:** Checks that a fresh backup file was created within the last 24 hours.
6. **Publishing Queue:** Checks that no posts are stuck in a delayed or pending state.
7. **Disk Space:** Monitors free storage on the host server (alerts when usage exceeds 85%).
8. **App Version & Safety Mode:** Displays the running version and whether live posting (`ALLOW_LIVE_MODE`) is on or off.

---

## 3. Alerts: What They Mean and What To Do

When an issue occurs, the system automatically sends an email to the configured recipients (`ALERT_EMAIL_RECIPIENTS`) and posts to the team chat webhook (`ALERT_WEBHOOK_URL`).

### Alert 1: "Scheduler Heartbeat Missing"
- **What it means:** The background worker that schedules crawler runs and publishes approved posts has stopped communicating for more than 5 minutes.
- **Impact:** Crawls will not start on schedule and approved posts will not publish automatically.
- **What to do:**
  1. Open a terminal on the server.
  2. Run the restart command:
     ```bash
     docker compose restart scheduler
     ```
  3. Refresh `/system/health/` after 1 minute to confirm the light turns green.

---

### Alert 2: "Nightly Backup Failed"
- **What it means:** The scheduled database backup failed to complete or could not be written to disk.
- **Impact:** You might not have a safe copy of yesterday's database.
- **What to do:**
  1. Check disk space (Alert 4 below).
  2. Run a manual backup from the terminal to see the immediate result:
     ```bash
     docker compose exec web python manage.py create_backup
     ```
  3. Check `/system/backups/` to confirm the new backup file appears in the list.

---

### Alert 3: "Disk Space Critical (Over 85%)"
- **What it means:** The server hard drive is filling up.
- **Impact:** If disk space reaches 100%, the database will refuse new writes and crash.
- **What to do:**
  1. Remove old unused Docker images:
     ```bash
     docker image prune -a
     ```
  2. Check the size of old log files or temporary scratch files in `backups/` or `media/`.
  3. Ensure the automated backup retention job has cleaned older copies (the system automatically keeps 14 daily and 8 weekly backups).

---

### Alert 4: "Crawl Run Failed or Paused"
- **What it means:** A crawl session encountered too many consecutive errors (such as 429 rate limit responses or 403 blocks from the website) and paused itself for politeness.
- **Impact:** No new events from that crawl run will be added until resumed.
- **What to do:**
  1. Visit the **Scraper Runs** page (`/scraper/runs/`).
  2. Review the run log to see which domain reported errors.
  3. Wait 30 minutes before manually resuming or triggering a new crawl so that the target website's rate limits reset.

---

### Alert 5: "Post Failed"
- **What it means:** An approved Instagram post could not be published (for example, invalid image aspect ratio, expired token, or Meta platform temporary outage).
- **Impact:** That specific post was moved to "Failed" status and was not published.
- **What to do:**
  1. Go to the **Posts** page in the dashboard.
  2. Click on the failed post to view the exact error message.
  3. If the error mentions an expired token, reconnect the Instagram account on the **Connection** page.
  4. Once resolved, click **Retry** on the post.

---

## 4. How to Restart Services

If you ever need to restart the application, use these commands on the server:

### Restarting Services with Docker Compose (Recommended)

To restart a single service:
```bash
# Restart the background scheduler
docker compose restart scheduler

# Restart the web application
docker compose restart web

# Restart the TLS proxy (Caddy)
docker compose restart proxy
```

To restart the entire platform:
```bash
docker compose restart
```

To see the real-time logs of a running service:
```bash
docker compose logs -f scheduler
docker compose logs -f web
```

### Restarting Services under WSL / Systemd Development
If running directly under Linux or WSL without Docker:
```bash
# Restart Gunicorn web server
sudo systemctl restart luma-web

# Restart Scheduler
sudo systemctl restart luma-scheduler
```

---

## 5. Backups: How to Find, Download, and Restore

### Finding and Downloading Backups
1. Sign in to the web dashboard as an Admin.
2. In the navigation bar, click **System** → **Backups** (or navigate to `/system/backups/`).
3. You will see a table with every available backup file, including its date, file size, SHA-256 fingerprint, and total row count.
4. Click **Download** on any row to save a copy directly to your computer.

### Restoring a Backup
Backups are saved as standard SQLite database files (or SQL dumps when running on PostgreSQL).

To safely restore a backup file into a test scratch database:
```bash
# Test restore onto a scratch database to verify file integrity
docker compose exec web python manage.py restore_backup backups/luma_backup_20261118T090000Z.sqlite3 --target scratch/test_restore.sqlite3
```

To restore onto the production database:
> ⚠️ **CAUTION:** Restoring over the production database will overwrite all existing tables. Only do this in a true disaster-recovery scenario.
```bash
docker compose exec web python manage.py restore_backup backups/luma_backup_20261118T090000Z.sqlite3 --target db.sqlite3
```

---

## 6. How to Rotate Encryption Keys

All Instagram access tokens and sensitive credentials are encrypted using an encryption key held in your environment (`FIELD_ENCRYPTION_KEY`).

If a team member leaves or a key needs to be replaced for routine security compliance:

1. **Generate a new key:**
   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
   *(Copy the generated string, e.g. `gAAAAABl...`)*

2. **Run the rotation command securely (keys are never typed into command arguments):**
   - **Option A (Interactive Prompt — Recommended):**
     ```bash
     docker compose exec web python manage.py rotate_encryption_key --prompt
     ```
     *(The terminal will prompt you to securely enter the current and new keys without showing them on screen)*

   - **Option B (Via Environment Variable):**
     ```bash
     export NEW_FIELD_ENCRYPTION_KEY="PASTE_YOUR_NEW_KEY_HERE"
     docker compose exec -e NEW_FIELD_ENCRYPTION_KEY web python manage.py rotate_encryption_key
     unset NEW_FIELD_ENCRYPTION_KEY
     ```

   The command safely decrypts all stored credentials with the old key, re-encrypts them with the new key in a single database transaction, and verifies row counts.

3. **Update your server environment file (`.env`):**
   Update `FIELD_ENCRYPTION_KEY` in `.env` with the new key so that future restarts use it:
   ```ini
   FIELD_ENCRYPTION_KEY=PASTE_YOUR_NEW_KEY_HERE
   ```

4. **Restart the containers:**
   ```bash
   docker compose restart web scheduler
   ```

---

## 7. Configuration Placeholders & Setting Up a New Server

When setting up on a new server, copy `.env.example` to `.env` and fill in the placeholders:

- `DJANGO_SECRET_KEY`: A long, unique 50+ character random string.
- `DOMAIN_NAME`: The public domain name where the app will be reached (e.g. `luma.yourdomain.com`).
- `ALERT_EMAIL_RECIPIENTS`: Comma-separated email addresses to receive urgent failure alerts.
- `ALERT_WEBHOOK_URL`: Optional webhook URL for your team chat (Slack, Discord, or Telegram).
- `S3_BACKUP_BUCKET`: Optional S3 bucket name if you want nightly backups copied off-server.
- `ALLOW_LIVE_MODE`: Keep this set to `false` until Spec 008 is accepted and you are ready for the live pilot.
