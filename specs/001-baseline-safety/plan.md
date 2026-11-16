# Spec 001 implementation plan

Status: owner-approved with amendments; steps 1-4 authorized. Active-database writes still require separate owner confirmation.

## Scope and inputs

Implement Spec 001 from `docs/spec-driven-plan.md` against the audited SQLite database. The owner confirmed that this is the active database, the 53 legacy posts must be preserved as drafts, and the WSL cron publisher may be removed. The cron entry is already removed and `crontab -l` was verified empty.

The referenced `docs/crawler-spec.md` and `docs/platform-plan.md` were not found in the repository, nearby code folders, or supplied attachments. This plan cannot claim conformance to those documents until they are supplied. Crawler-specific policy changes will not proceed on assumptions that could conflict with them.

## Current implementation facts

- Django/Scrapy project, SQLite database, 53 `InstagramPost` rows all currently `scheduled`.
- `run_instagram_posts` includes direct Meta API calls behind `--publish` and currently does not have a Practice-only guard.
- `InstagramPost` has only `scheduled`, `published`, and `failed` statuses.
- Existing URL canonicalisation is in `crawler/urls.py`; the audit found 12 malformed failed event targets.
- Event descriptions are stored as a plain string; seven active India events currently have blank descriptions.
- Geocoding command exists, but provider selection is not gated by `GEOCODER_PROVIDER`.
- Event export exists; host export command does not.
- Existing pytest setup and tests are present. `scripts/verify.sh` has been added as a minimal runner; lint is not configured yet.
- Git was initialized after `.gitignore` was created. Initial rollback commit: `c978ac4 Baseline: snapshot existing Luma crawler`.

## Technical approach

1. **Establish a safe rollback point before data changes.** Make a fresh SQLite backup outside the workspace with SQLite's online backup API. Restore it to a scratch SQLite file and compare per-table row counts. Record both file paths and outcomes without exposing secret values. Keep the backup in a durable folder, not `%TEMP%`.
2. **Disable the legacy publisher first.** Change `run_instagram_posts` so every invocation exits nonzero with a clear disabled/Practice-only message before planning or network calls. Remove or neutralize the cron wrapper so manually invoking it cannot publish. Keep the crontab empty. Add tests that patch/guard HTTP and prove no request can be made for all supported arguments.
3. **Preserve and draft the legacy queue.** Add a non-publishable `draft` state and a data migration that updates existing `scheduled` rows to `draft`, without deleting or recreating rows. Before applying it, write every existing database primary key (and event ID for traceability) to a dated, non-secret text/CSV artifact. Verify exactly 53 original rows remain and all are drafts after migration. The publisher's selection query must never include drafts.
4. **Add parser fixtures and regression tests before parser edits.** Use sanitized saved fixtures for the listed page types, including a long `.spark-content[dir=auto]` description and a no-description event. Tests should identify the matching AC in their docstrings and prove list items, paragraphs, and fallback behavior.
5. **Canonicalise targets at creation boundaries.** Reuse `crawler.urls.canonicalise`, locate every `CrawlTarget` creation path, and add tests for host/scheme/query/trailing-slash variants. Implement `clean_targets` with read-only default behavior. `--apply` should run transactionally, preserve event links and target metadata, and report each merge. Do not run `--apply` until its dry-run output has been reviewed against the live database and a backup exists.
6. **Track description outcomes explicitly.** Add `description_status` with `present`, `blank`, and `confirmed_empty`; backfill existing rows from stored descriptions. Add a retry command that selects India blanks, uses the crawler's existing polite settings, records successful empty checks, and respects stop behavior on repeated 403/429. Do not run a live retry until the missing crawler spec has been supplied and the owner approves a smoke-run scope.
7. **Gate geocoding.** Add `GEOCODER_PROVIDER` defaulting to `none`. Provider `none` must make no network calls and save no values. Keep Nominatim's request interval at one second, truthful User-Agent, and cache. Use mocks for normal/403 tests; never use the public endpoint to verify the implementation.
8. **Make exports repeatable.** Add a host export command and run both India event and host exports with date-stamped names. Compare CSV row counts to the appropriate DB queries and validate required headers. Avoid including secrets or unnecessary personal information.
9. **Add secret hygiene and verification.** Add `.gitignore` entries for `.env` and local artifacts; update `.env.example` with names only; add a scanner test with a fake token and a clean-repository scan. Extend `scripts/verify.sh` to run pytest, `manage.py check`, migration check, and a configured linter. Since there is no Git repository, the scanner should scan candidate source files while explicitly excluding `.env`, database files, exports, logs, virtualenvs, and caches.

## Migration and data safety

- Expected schema migration: add `InstagramPost.draft` choice and `Event.description_status` (with a data backfill). No existing columns or rows are to be dropped.
- Migration must be tested on a scratch copy of the current database and a fresh database. The post migration keeps all post primary keys and changes only the status of the 53 queued rows. The event field backfill marks every nonempty description `present` and empty descriptions `blank`; `confirmed_empty` is reserved for a completed fetch/check.
- The migration's reverse path must restore the former status for posts where practical. Because several former statuses may collapse to `draft`, store/record pre-migration IDs and statuses so rollback can restore the original values exactly. If that cannot be made safely reversible, stop and record a deviation before applying it.
- Do not restore a whole-database backup over newer crawl data without stopping writers and confirming the rollback boundary with the owner.

## Test-first task sequence

1. Add tests for publisher hard-stop/no HTTP and migration preservation; run them and confirm they fail for the intended reason.
2. Implement publisher disablement and migration; run focused tests, then scratch-database migration/rollback checks.
3. Add fixture parser tests; implement only failures they demonstrate.
4. Add URL canonicalisation and `clean_targets` dry-run/apply tests; test merges inside transactional test data only.
5. Add description-status and retry-command tests; use mocked responses and clock/rate controls.
6. Add geocoder provider and 403 tests; use a mocked session and assert provider `none` opens no socket.
7. Add host export and secret scanner tests; regenerate date-stamped exports and compare counts.
8. Run `scripts/verify.sh`, `python manage.py check`, and `python manage.py makemigrations --check --dry-run`; capture exact output in `STATUS.md`.

## Risks and rollback

- **Accidental live publish:** cron is removed; code hard-stop is the first change; credentials are not added. Verify the crontab remains empty and test no HTTP calls before migrating statuses.
- **Data loss in target merge:** default is dry-run; apply uses a transaction, preserves links, and follows a fresh tested backup.
- **Migration rollback:** preserve IDs and original statuses; prove reverse on a scratch copy before applying to the active database.
- **Crawl disruption or policy mismatch:** do not launch live crawling until the crawler spec is supplied; tests use fixtures and mocks.
- **Export leakage:** inspect field lists and run secret scanning before sharing or copying exports.
- **No version-control rollback:** there is no `.git`; keep a file-level change manifest and database backups. Stop if a reliable code rollback checkpoint cannot be established.

## Rollback procedure

If a migration or data operation fails before new crawl writes occur, stop application writers, preserve the failed database for diagnosis, and restore the immediately preceding backup to a separate scratch path first. Verify table counts and critical model counts before considering any active restore. Prefer reversing the migration where it is proven safe. Never overwrite the active database automatically. The cron stays removed and the publisher remains disabled through rollback.

## Owner-approved amendments and current gate

The owner approved this plan with these amendments: create `.gitignore` before `git init`, make one initial rollback commit; use the SQLite online backup API and durable storage; add the backup and restore-test scripts; reverse only the saved 53 IDs on scratch; after other work passes, allow a live check of at most the seven blank-description events and stop on any 403/429; run Ruff on new and changed files only without reformatting existing code. Steps 1-4 are authorized. Ask before any write to the active database. The crawler spec and platform plan are still being exported by the owner and will be added when available.
