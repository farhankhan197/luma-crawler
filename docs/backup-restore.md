# SQLite backup and restore test

## Create a backup

From the project directory in WSL:

```bash
scripts/backup_db.sh
```

The script reads the configured SQLite database through SQLite's online backup API. It writes a timestamped database and JSON manifest to `$HOME/.local/share/luma_crawler/backups` by default. Set `LUMA_BACKUP_DIR` to another durable location if needed. It validates `PRAGMA integrity_check`, confirms every table and row count against the source, and records a SHA-256 digest. Backup files are created with owner-only permissions.

The backup directory should be included in the owner's normal disk backup plan and should not be inside the repository. The script refuses non-SQLite database engines.

## Test restoring a backup

```bash
scripts/test_restore.sh "$HOME/.local/share/luma_crawler/backups/luma_crawler_YYYYMMDDTHHMMSSZ.sqlite3"
```

The test opens the backup read-only, uses SQLite's online backup API to restore it into a temporary scratch directory, runs `PRAGMA integrity_check`, and compares every table and row count. The scratch copy is automatically removed after the test. It never overwrites or modifies the active database.

## Restore procedure

1. Stop the web app, crawler, and scheduler so the database has no writers.
2. Preserve the current database file separately before any restore.
3. Run `scripts/test_restore.sh` against the selected backup and confirm the manifest digest.
4. Restore to a new file using SQLite's online backup API, as `test_restore.sh` does. Do not restore over the active file as part of a test.
5. Verify the new file with `PRAGMA integrity_check` and compare its table counts with the manifest before switching the application to it.
6. Keep the original database untouched until the application has been checked against the restored file.

## Verification record

The repeatable script created `C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261116T055727Z.sqlite3`; its manifest records integrity `ok`, all 19 table row counts, and SHA-256 `516b2cecf04297e7f47a3d4b6129cfd57e9fc17207cfd668f9f1eeb9097d84b4`. `scripts/test_restore.sh` restored it to scratch, verified all 19 tables and returned integrity `ok`. The command output is recorded in `specs/001-baseline-safety/STATUS.md`.
