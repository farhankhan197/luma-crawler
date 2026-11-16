# Phase 0 baseline audit

Audit date: 2026-11-16 (Asia/Kolkata)  
Workspace: `C:\Users\farha\code\luma_crawler`

This began as a read-only audit of the existing project and database. On 2026-11-16, the owner confirmed this is the active database, instructed that all 53 posts be preserved as drafts, authorized removing the WSL publisher cron entry, and asked for the crawler spec and platform plan to be exported. The cron entry has since been removed; no application data or queued post rows have been changed.

## Backup and repository state

- Database: SQLite, configured by the default `DATABASE_URL` fallback in `config/settings.py`; database file is `db.sqlite3` (121,393,152 bytes).
- Backup: `C:\Users\farha\AppData\Local\Temp\luma_crawler_phase0_20261116_103019.sqlite3` (121,393,152 bytes). It is outside the workspace. SQLite `PRAGMA integrity_check` returned `ok` on the source database. The backup has not been restored to a separate scratch database yet.
- Git: this workspace has no `.git` directory and `git status --short` / `git log --oneline -20` cannot run (`fatal: not a git repository`). There is no repository history or tracked/untracked diff available to report.
- After the audit, the owner authorized Git initialization. `.gitignore` was added first, then commit `c978ac4` was created as the initial rollback point. It excludes `.env`, SQLite databases, exports, logs, caches, virtual environments, and generated crawl artifacts.
- `.gitignore` is absent. `.env` exists and is not proven ignored. Only variable names were inspected; no values were recorded. Names found: `DATABASE_URL`, `CRAWLER_CONTACT_EMAIL`, `USE_PROXIES`, `PROXY_CSV_PATH`, `PROXY_HEALTHCHECK_URL`, `CRAWL_MAX_CONCURRENCY`, `CRAWL_START_DELAY`, `RECRAWL_FUTURE_HOURS`, `HOST_YIELD_DECAY`, `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `ALLOWED_HOSTS`, `SCHEMA_DRIFT_THRESHOLD`, `RECRAWL_MIN_HOURS`, `RECRAWL_MAX_DAYS`, `FRONTIER_BATCH_SIZE`, `STALE_THRESHOLD_MINUTES`.
- `.env.example` exists but does not list the Instagram environment variable names found in the checked-in publisher implementation.
- `docs/crawler-spec.md` and `docs/platform-plan.md` are not present in this workspace, and were not included with the pasted text. They must be supplied/exported before a later spec relies on them.

## Verification commands

Commands run:

```text
python manage.py showmigrations
python manage.py check
python manage.py makemigrations --check --dry-run
```

Results: all listed migrations are applied, Django reported `System check identified no issues (0 silenced)`, and `makemigrations` reported `No changes detected`. Installed Django version: 6.1.3. The project requirements specify Django `<6.0`, so the current interpreter environment differs from the declared range.

The project already has `pytest.ini`, pytest/pytest-django requirements, and tests under `tests/`; the test suite was not run during this audit. A minimal `scripts/verify.sh` was added after the audit; it has not been run and lint remains optional until configured.

## Database counts

Database tables and row counts:

| Table/model | Rows |
| --- | ---: |
| Host | 2,765 |
| Event | 2,358 |
| EventHost | 3,305 |
| EventSnapshot | 2,758 |
| CrawlTarget | 71,111 |
| Proxy | 0 |
| CrawlRun | 18 |
| SchemaObservation | 3,473 |
| InstagramPost | 53 |
| Django auth users/groups/sessions | 0 / 0 / 0 |

India is stored as `country='IN'` in the event rows. Of 204 active India events, 197 have a nonempty description and 7 have a blank description. 203 events have at least one host link; there are 336 India event-host links and 257 distinct related hosts. Of those hosts, 256 have `last_crawled_at`; 202 have nonempty `social_links`; 106 have Instagram references in `social_links` (not verified accounts).

`InstagramPost` has 53 rows, all currently `scheduled`.

### CrawlTarget status/kind counts

| Kind | Status | Rows |
| --- | --- | ---: |
| category | done / failed / pending | 36 / 12 / 4 |
| city | done | 3 |
| event | done / failed / in_progress | 202 / 12 / 1 |
| host | done / pending | 256 / 2,050 |
| seed | done / pending | 4,482 / 64,053 |

There are 12 malformed failed event-target URLs lacking the slash after the scheme: `https:hbpqcuhj`, `https:o6ijcouo`, `https:xbuso0bj`, `https:anibhszi`, `https:builders-delhi`, `https:x72oq3j5`, `https:w7ewq1cb`, `https:iirgktzl`, `https:dk5zmvyv`, `https:6r8hgxec`, `https:a6eb2hji`, and `https:on0rmr9v`. No target cleanup was performed. One event target (`https://luma.com/zmklhlv6`) is currently `in_progress`.

The seven India events with blank descriptions are:

| Luma ID | Event | URL value in database |
| --- | --- | --- |
| `evt-AMO9qFK0DObbBQg` | Investor Due Diligence + Testimonials | `zfz4ekpt` |
| `evt-85qAhZxJqBfN2n8` | Valuation And Pitch Deck | `vhhpwsuw` |
| `evt-onVWx4DzQncQE0s` | Build Agents with Omega | `future-bzpc` |
| `evt-T42FdFAULP6mSLS` | Legal Readiness For Fundraise: Term Sheet, SHA, SSA | `dhjsu945` |
| `evt-uB9G34UmNK91XxH` | The Entrepreneurial Foundation: Cultivating The Founder's Mindset | `w5ao2k0d` |
| `evt-pPEWglbk5ry9mTe` | Fundraise Overview: Price Rounds And CCDs | `hdp9f1s9` |
| `evt-RaaZlYwiPvdwtwt` | Children Day | `q2utpbd1` |

## Export comparison

The existing event export `exports/india_events_2026-11-15.csv` contains 204 data rows. A fresh `export_events --format csv --india-only` to a temporary file also contained 204 rows, matching the database count. Its header is `name,description,start_at,cover_url,city,lat,lng,url,venue_name,address,location_source`.

The existing host CSV `exports/india_event_hosts_2026-11-15.csv` contains 257 rows, matching the number of distinct India-related hosts. There is no host export management command in `lumacrawl/management/commands/`; the fresh-export comparison for hosts was therefore limited to the existing CSV row count versus the database.

## Cron and publisher safety

`wsl.exe ... crontab -l` returned:

```cron
*/15 * * * * /bin/bash /mnt/c/Users/farha/code/luma_crawler/scripts/run_instagram_posts_cron.sh
```

The script passes `--publish --posts-per-day 2` to `run_instagram_posts`. That command has a live Meta API publishing path when `INSTAGRAM_USER_ID` and `INSTAGRAM_ACCESS_TOKEN` are present in its environment. Those names are absent from `.env`, but the process environment was not exhaustively audited. The configured Python executable exists under WSL. The script writes to `logs/instagram_cron.log`; the `logs` directory did not exist at audit time, so there were no last-50 log lines to inspect. After the audit, the owner authorized removing the cron entry; `crontab -l` is now empty.

This differs materially from the status note's implication that the cron is merely an inert schedule: it was configured to run a command with `--publish`, and 53 scheduled rows remain eligible under the current code. The scheduled cron has been removed by owner approval. Code-level publisher disablement and moving the rows to drafts remain pending Spec 001 implementation and plan review.

## Comparison with 16 November status note

| Area | Status note | Audit finding | Difference |
| --- | --- | --- | --- |
| Database | Not specified | SQLite, 121,393,152 bytes | Resolved; note omitted engine. |
| Events | 204 active India events; 197 described; 7 blank | Same | Matches. |
| Hosts | 257; 256 crawled; 336 links; 203 events with hosts; 106 Instagram references | Same counts | Matches. 202, rather than all 257, currently have nonempty `social_links`. |
| Crawl targets | Some malformed duplicates | 12 malformed failed event URLs; 1 event in progress; 71,111 targets total, including 64,053 pending seed rows | Target queue is substantially larger than the note describes. No merge/dedup audit applied. |
| Exports | Nov 15 event and host exports | 204 event CSV rows and 257 host CSV rows; current DB counts match | Counts match; no host export command exists for repeatable regeneration. |
| Geocoding | Command and migration exist; no values saved | Migration 0005 applied; fields exist | Matches the note; provider configuration was not probed over the network. |
| Instagram | 53 scheduled posts, publisher command, 15-minute WSL cron; no credentials in `.env` | 53 scheduled; cron actively invokes `--publish`; cron Python exists; log directory absent; `.env` omits Instagram names | Safety state is more urgent than implied. No account credentials were added or read. |
| Git / secrets | Not covered | No Git metadata or `.gitignore`; `.env` exists | New baseline gaps. |
| Checks | `check` and migration check passed; tests not run | Both checks pass; tests exist but were not run; Django 6.1.3 is installed although requirements cap at `<6.0` | Checks match; environment version mismatch found. |
| Platform docs | Crawler spec and platform plan to be in `docs/` | Neither file is present | Required source documents are missing. |

## Owner decisions and remaining dependencies

- Confirmed: this SQLite database is the active database.
- Confirmed and completed: preserve all 53 legacy posts as drafts. Migration 0006 converted the recorded IDs and retained every row.
- Confirmed and completed: remove the WSL publisher cron entry; `crontab -l` is now empty.
- Confirmed and completed: apply migration 0006 to the active database. All 53 recorded posts now have status `draft`; no scheduled posts remain. Event descriptions are classified as 197 `present` and 7 `blank` for active India events.
- Outstanding: provide `crawler-spec.md` and `platform-plan.md`. A search of the project, nearby code folders, and supplied attachments found neither source. Only `spec-driven-plan.md` was supplied and copied into `docs/`; the missing documents cannot be exported without their source contents.
- Outstanding: review the proposed Spec 001 implementation plan in `specs/001-baseline-safety/plan.md` before any model, database, publisher, or export implementation starts.
