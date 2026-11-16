# Spec 001 tasks

| Task | Requirement IDs | Files | Verification | Status |
| --- | --- | --- | --- | --- |
| TASK-001-01: Online SQLite backup and scratch restore procedure | REQ-001-01 | `scripts/backup_db.sh`, `scripts/test_restore.sh`, `docs/backup-restore.md` | Run backup, then `scripts/test_restore.sh <backup>`; compare integrity and all table counts | Done; evidence in `STATUS.md` |
| TASK-001-02: Disable the legacy Instagram publisher and remove its cron entry | REQ-001-02 | `lumacrawl/management/commands/run_instagram_posts.py`, `tests/test_instagram_safety.py` | Command refuses all supported arguments; no HTTP call; WSL crontab empty | Done; evidence in `STATUS.md` |
| TASK-001-03: Add a non-publishable draft state and reversible description-status migration for the recorded legacy IDs | REQ-001-03, REQ-001-08 | `lumacrawl/models.py`, `lumacrawl/migrations/0006_*.py`, `lumacrawl/migrations/legacy_instagram_post_statuses.json`, `scripts/test_legacy_migration.py` | Forward/reverse migration round trip on a restored scratch copy; sentinel post outside saved IDs remains unchanged | Done; active database migration approved and applied; description retry remains open |

Remaining tasks will be added in order as their tests and implementation start. Each task will identify requirement IDs, files, and the proving command.
