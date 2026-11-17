# Spec 003 status

Status: in progress; TASK-003-01 complete; TASK-003-02 through TASK-003-06 implemented pending verification (2026-11-17).

## Approved decisions

- Detached process per crawl and a `run_scheduler` command; no Celery, Redis, or cron.
- Linux/WSL uses `start_new_session=True`; Windows uses detached process creation flags.
- Development starts `python manage.py run_scheduler` manually; systemd is used on the server.
- Scheduler checks stale crawl processes and writes its own heartbeat.
- Database conditional unique constraint protects the active-run slot.
- SQLite uses WAL and a busy timeout until Postgres is introduced in Spec 007.
- Admin and Scraper Operator may change crawl scope; only Admin may change request rate. Proxies remain off by default and are built last.
- No live crawling in Spec 003.

## TASK-003-01

Started test-first. Active database pre-migration inventory:

- SQLite; 71,099 `CrawlTarget` rows, including 2,306 legacy `host` rows.
- Legacy classification: 441 host rows match a `Host.kind=user` by `luma_id`; 1,865 unlinked host rows use `/user/`; zero ambiguous rows.
- 2,765 `Host` rows, all with kind `user`.
- 18 `CrawlRun` rows; none unfinished.
- No migration or active database write has occurred yet.

The audit's 204 India events and 257 India-linked hosts are subsets of the database totals: the database contains 2,358 events and 2,765 hosts overall. All 2,306 legacy host targets were profiles (441 matched `Host.kind=user`; the other 1,865 used `/user/`); none matched a calendar Host or calendar route.

The default `CrawlScope` is India (`IN`) with unrestricted Indian cities and categories. The spider's country aliases remain `IN`, `India`, `Bharat`, and `भारत`; this reproduces the existing India-only target claiming and event expansion behavior. City/category selections further restrict the India boundary when configured.

## TASK-003-02 through TASK-003-06 implementation summary

- Run lifecycle: detached child launch, DB-enforced active slot, pause/resume/stop, process-identity watchdog, scheduler heartbeat, and Admin block notifications. Run permissions use the centralized role matrix.
- Scheduling/scope: timezone-aware weekly/daily schedules, due-time execution in `run_scheduler`, five upcoming run times in the schedule view, versioned/audited scope, Admin-only request-rate view, and server hard ceiling.
- URL intake/queue: typed manual submissions, canonicalization, duplicate/re-crawl handling, CSV/paste partial results, parse-time type mismatch, top priority, source tracking, and audited Retry/Cancel/Bump.
- Run monitoring: five-second HTMX polling and completion emails to active Admin/Scraper Operator accounts.
- Proxies: existing import and middleware already filter to elite/anonymous HTTP(S), use score-weighted selection, cooldown, and direct fallback. Added an Admin-only interface, explicit upload/dry-run import, runtime toggle (config default remains false), and shared global request limiter.

## Environment verification limitation

The Windows global Python 3.12 environment lacks `pyotp`, a required dependency. The project `.venv` is Linux Python 3.14; invoking WSL from this managed workspace returned `Wsl/E_ACCESSDENIED`, and Git Bash likewise returned `Bash/E_ACCESSDENIED`. Therefore application tests and `scripts/verify.sh` have not yet run for TASK-003-02 onward. This must be resolved in a permitted project Python environment before the spec can be marked complete. No active database migration has been applied beyond the previously accepted 0007 foundation migration.

### Backup and migration evidence

Fresh SQLite online backup, stored outside the repository before any migration:

```text
C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261117T044913Z.sqlite3
integrity_check: ok
tables: 26
SHA-256: 6eb6530e54444cc2200bfd4bda1ddceae97d6d33ba62a2f3ae8398e4cc8515c9
```

The disposable-copy forward and reverse proof was run with:

```text
python scripts/test_spec003_migration.py C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261117T044913Z.sqlite3
```

Output summary: forward and reverse passed; 71,099 target IDs preserved; 2,306 host rows restored on reverse; forward classification produced 2,306 `host_profile`, zero `host_calendar`, and zero ambiguous rows; both copies reported `integrity_check=ok`; concurrent run claims from two processes resulted in one accepted and one database-rejected insert. Temporary copies were removed.

Active migration:

```text
python manage.py migrate lumacrawl 0007_spec003_foundation --noinput
Applying lumacrawl.0007_spec003_foundation... OK
Spec 003 target migration: total=71099, host_profile=2306, host_calendar=0, ambiguous=0; no rows dropped.
```

Post-migration active database: integrity `ok`; SQLite `journal_mode=wal`, `busy_timeout=60000`; 71,099 targets with 2,306 `host_profile`; 18 historical runs marked completed, zero active; 2,358 events, 2,765 hosts, and 53 Instagram posts retained; `USE_PROXIES=False`.

### Verification

```text
python -m pytest -q
123 passed in 40.09s

python manage.py check
System check identified no issues (0 silenced).

python manage.py makemigrations --check --dry-run
No changes detected

python scripts/test_sqlite_concurrency.py
SQLite concurrent writes passed: journal_mode=wal, processes=2, rows=200, busy_timeout_ms=60000

ruff check --select E4,E7,E9,F <changed Python files>
All checks passed!
```

The new foundation tests were first run before implementation and failed because `CrawlRun.status`/`active_slot`, the host-kind constants, and WAL mode were not yet present. After implementation, all five Spec 003 foundation tests passed; the full test run also includes the target migration and exclusion tests.

No live crawl was run. No ambiguous production target rows were found.
