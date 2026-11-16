# Spec 001 status

Status: in progress; implementation and verification substantially complete. Acceptance remains owner-controlled.

Phase 0 audit evidence is recorded in [docs/baseline.md](../../docs/baseline.md). Owner decisions received: SQLite is the active database; preserve the 53 posts as drafts; remove the WSL cron publisher entry; export the crawler spec and platform plan. The cron entry was removed and `crontab -l` was verified empty. At the time of the initial audit, no application data had been changed; the approved Spec 001 code and database changes are recorded below.

The crawler spec and platform plan were not found in the workspace or supplied attachments, so they remain outstanding source documents. The owner approved the Spec 001 implementation plan with six amendments. A later explicit instruction authorized the two remaining active database updates; both are complete and backed up, with evidence below.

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

## TASK-001-04 / REQ-001-04 and REQ-001-05: tests and fixtures

Added sanitized fixtures for long structured event descriptions, events with no descriptions, hosts, and calendars. The parser now retains all paragraphs and list items under `.spark-content[dir=auto]`; tests also cover empty descriptions. Updated `scripts/verify.sh` to run the checks, full pytest suite, tracked-secret scan, and Ruff on changed Python files only. It accepts `RUFF_FILES` to support explicit changed-file lists in environments where Windows/WSL Git report different line endings.

Verification on 2026-11-16:

```text
python -m pytest -q
92 passed in 2.01s

python manage.py check
System check identified no issues (0 silenced).

python manage.py makemigrations --check --dry-run
No changes detected

python scripts/check_secrets.py
Secret check passed: no token-like strings in tracked files.

ruff check --select E4,E7,E9,F <changed Python files>
All checks passed!
```

The first WSL verification run exposed that WSL sees CRLF/LF differences across the checkout, causing lint to scan legacy files. The verify script now provides `RUFF_FILES` for a precise changed-file list; Ruff was run explicitly on all changed/new Python files and passed. No whole-repository formatting was performed.

## TASK-001-05 / REQ-001-06 and REQ-001-07: canonical URLs and safe target cleanup

Added the shared URL canonicalizer and `clean_targets`, which defaults to a read-only dry run, finds malformed URLs and duplicate groups, and merges targets while preserving associated data when explicitly applied. The initial active-DB dry run found 12 malformed duplicate groups / loser rows. The owner later approved applying it; it normalized the malformed targets and merged the 12 duplicate rows. A post-apply dry run found no remaining duplicates or noncanonical URLs.

## TASK-001-06 / REQ-001-08: bounded description retry

Added a command capped at seven pages, requiring a truthful contact email and at least 1.1 seconds between requests. It obeys robots.txt, uses AutoThrottle and one request at a time, bypasses proxies, stops on any 403/429, verifies the Luma event ID, and writes fetched results to JSONL by default without database updates. Updated its spider start method for Scrapy 2.19's async start interface after the initial invocation returned no requests.

The approved live check ran on 2026-11-16 against the seven blank India events. It fetched seven event pages; each returned HTTP 200, was recognized as an event, and matched the expected Luma ID. All seven confirmed the description is genuinely empty. No 403/429 occurred. Responses are saved in `exports/description_retry_2026-11-16.jsonl`. After the owner explicitly approved applying them, the guarded transaction marked all seven `confirmed_empty`.

## TASK-001-07 / REQ-001-09: provider-gated geocoding

Added `GEOCODER_PROVIDER`, default `none`, and made the geocoder return without network calls or DB updates in that mode. The only enabled provider remains policy-gated Nominatim with contact, caching, a one-request-per-second ceiling and stop behavior on 403. `python -m pytest tests/test_geocoding.py -q`: 2 passed.

## TASK-001-08 / REQ-001-10: dated exports

Regenerated India-only event and related-host CSVs from the active database on 2026-11-16. Event CSV has 204 data rows; host CSV has 257 rows. Both were copied to the Desktop. Exports include the event description, start time, cover, city, coordinates, URL, and available venue/address fields.

## TASK-001-09 / REQ-001-11: secret handling

`.env` and generated exports/databases remain ignored; `.env.example` lists configuration variable names with blank values. Added `scripts/check_secrets.py` and its tests. The scanner found no token-like strings in tracked files. Secret scan tests: 3 passed.

## Approved active-database updates completed (2026-11-16)

Before writing, created the durable online backup `C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261116T092101Z.sqlite3`, integrity `ok`, 19 tables verified, SHA-256 `598fe06d66bc8a2739b27484912267eaa58a49d7cb82e3b2c0f33ad8a430d582`.

The owner then explicitly authorized the pending active-database updates. `python manage.py clean_targets --apply` normalized the 12 malformed targets and merged 12 duplicate rows. A subsequent dry run reported zero noncanonical targets and zero duplicate groups. The retry command fetched the same seven event pages, verified all seven HTTP 200 responses and event IDs, confirmed all descriptions empty, then saved `confirmed_empty` for those seven rows. The command's guarded transaction verified all selected rows were still blank before writing.

Post-change counts: 204 active India events; 197 `present`, 7 `confirmed_empty`; 53 Instagram posts, all `draft`; zero duplicate URL groups. `scripts/test_restore.sh` against the pre-change backup passed: 19 tables and `integrity_check=ok`. Post-update checks passed: 92 tests, Django check, migration check, secret scan, Ruff on changed Python files, and `git diff --check`.

## Remaining actions and scope

- Spec 001 acceptance remains owner-controlled. The implementation is complete and verified; the owner may review and accept it.
- The source `crawler-spec.md` and `platform-plan.md` exports have not appeared in the workspace or supplied files, so they cannot be created from the status note alone.
- Requirement-labeled commits and owner acceptance remain outstanding. Spec acceptance is the owner's decision.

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
