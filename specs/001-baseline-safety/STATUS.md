# Spec 001 status

Status: draft; implementation not started.

Phase 0 audit evidence is recorded in [docs/baseline.md](../../docs/baseline.md). The database backup is outside the repository. Owner decisions received: SQLite is the active database; preserve the 53 posts as drafts; remove the WSL cron publisher entry; export the crawler spec and platform plan. The cron entry was removed and `crontab -l` was verified empty. No database rows or code have been changed for Spec 001.

The crawler spec and platform plan were not found in the workspace or supplied attachments, so they remain outstanding source documents. The owner approved the Spec 001 implementation plan with six amendments; steps 1-4 are authorized, but any operation that changes the active database still requires a separate confirmation.

## TASK-001-01 / REQ-001-01: backup and restore

Implemented `scripts/backup_db.sh`, `scripts/test_restore.sh`, and `docs/backup-restore.md`.

Commands and results:

```text
LUMA_BACKUP_DIR=/mnt/c/Users/farha/Documents/LumaCrawlerBackups scripts/backup_db.sh
Backup: C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261116T055727Z.sqlite3
Manifest: C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261116T055727Z.manifest.json
SQLite integrity_check: ok
Tables verified: 19
SHA-256: 516b2cecf04297e7f47a3d4b6129cfd57e9fc17207cfd668f9f1eeb9097d84b4

bash -n scripts/backup_db.sh scripts/test_restore.sh
SHELL_SYNTAX_OK

scripts/test_restore.sh /mnt/c/Users/farha/Documents/LumaCrawlerBackups/luma_crawler_20261116T055727Z.sqlite3
Scratch restore passed: 19 tables; integrity_check=ok
```

The backup used SQLite's online backup API. Its table counts match the source; restore was tested in a temporary scratch directory and did not write to the active database. Active-database rows remain unchanged.

## TASK-001-03 / REQ-001-03 and REQ-001-08: recorded-ID migration

Added the `draft` post status and `Event.description_status`; created migration `0006` and `legacy_instagram_post_statuses.json` from the durable backup. The migration refuses a partial or status-mismatched set of recorded IDs, changes only those recorded posts, and restores only those IDs on reverse. Event description state is backfilled from existing descriptions.

Command:

```text
python scripts/test_legacy_migration.py C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261116T055727Z.sqlite3
Applying lumacrawl.0006_event_description_status_alter_instagrampost_status... OK
Unapplying lumacrawl.0006_event_description_status_alter_instagrampost_status... OK
Scratch migration round trip passed: 53 recorded IDs restored; unrecorded post 54 stayed published.
```

The test creates a disposable copy from the backup, migrates forward, creates a scratch-only sentinel post outside the recorded ID list, reverses the migration, and confirms all 53 saved statuses are restored while the sentinel remains `published`. The scratch directory is removed automatically. The active DB was untouched during this scratch proof; it was subsequently migrated after the owner explicitly approved it.

Additional checks against a scratch copy:

```text
python manage.py check
System check identified no issues (0 silenced).

python manage.py makemigrations --check --dry-run
No changes detected

ruff check --select E4,E7,E9,F scripts/test_legacy_migration.py lumacrawl/models.py lumacrawl/migrations/0006_event_description_status_alter_instagrampost_status.py tests/test_parsers.py
All checks passed!
```

Ruff was scoped to changed Python files and standard correctness rules; existing files were not reformatted.

## TASK-001-02 / REQ-001-02: publisher disabled

Removed the legacy planning and Meta publishing implementation from `run_instagram_posts`. Every supported invocation now raises a clear `CommandError` before database access or network activity. The WSL cron entry was removed earlier with owner approval; `crontab -l` was verified empty.

Test-first evidence:

```text
Before implementation: python -m pytest tests/test_instagram_safety.py -q
4 failed because the command returned successfully (expected red result).

After implementation: python -m pytest tests/test_instagram_safety.py -q
4 passed

ruff check --select E4,E7,E9,F lumacrawl/management/commands/run_instagram_posts.py tests/test_instagram_safety.py
All checks passed!
```

The test covers no arguments, `--plan`, `--publish`, and `--publish --dry-run`, and asserts that no HTTP POST occurs. AC-001-02 is passing for the command and cron.

### Active database application (owner approved 2026-11-16)

The owner explicitly approved applying migration 0006 to the active SQLite database. The durable pre-migration backup is `C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261116T055727Z.sqlite3`.

Command and result:

```text
python manage.py migrate lumacrawl 0006 --noinput
Applying lumacrawl.0006_event_description_status_alter_instagrampost_status... OK

Recorded legacy posts: 53 total; 53 draft; 0 scheduled
India events: 197 present descriptions; 7 blank descriptions
```

`showmigrations` shows 0001–0006 applied. `python manage.py check` reports no issues and `python manage.py makemigrations --check --dry-run` reports no changes. AC-001-03 now passes on the active database. AC-001-06 remains open until the seven blank descriptions are retried and each result is recorded.
