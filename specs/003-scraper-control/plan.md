# Spec 003 implementation plan

Status: approved by owner (2026-11-17)

## Source alignment

This plan follows Spec 003 in `docs/spec-driven-plan.md`, the Scraper scheduling and run control section and Scraper page table in `docs/platform-plan.md`, and the crawl frontier, target model, polite-rate and proxy rules in `docs/crawler-spec.md`. It delivers Runs, Run detail, Schedules, Scope, Submit URLs, Queue, and Proxies. Host sweep behavior remains in Spec 004.

The owner approved these implementation choices on 2026-11-17: detached process per run; a `run_scheduler` command; no Celery, Redis, or cron; manually run the scheduler during development and use systemd only on the server. The scheduler owns both stale-run detection and its own health heartbeat.

Role access follows the accepted Spec 002 permission table and platform plan. Admin and Scraper Operator manage crawl scope; only Admin changes request-rate limits and manages proxies. Page Manager can submit URLs. The initial draft incorrectly made all Scope changes Admin-only; this correction is recorded in `DEVIATIONS.md`.

## Existing implementation findings

- `CrawlTarget` currently has a single `host` kind and has no `source` field.
- `CrawlRun` currently stores start/finish timestamps and JSON stats only. `crawl_luma` creates a run then blocks while `subprocess.run` executes Scrapy.
- The spider already checks for a disabled/blocked control state around scheduling and claims; these hooks need inspection and adaptation to the required singleton control/run lifecycle.
- India filtering is present in seeding and spider paths. Scope changes need a shared, persisted configuration used at discovery boundaries, preserving India as the initial selection.
- A proxy model and middleware already exist. The crawler spec requires `load_proxies` to retain only elite/anonymous HTTP/HTTPS rows, dropping transparent anonymity and skipping SOCKS4/SOCKS5. Compare current import and middleware behavior against that rule and list all differences before changing proxy behavior. Proxies remain off by default (`USE_PROXIES=false`) and are implemented last.
- SQLite currently has a 60-second driver timeout and a 30-second `busy_timeout` pragma, but no WAL setting or two-process write proof. Add WAL mode and retain a busy timeout; test concurrent writes from two processes.
- The active database is SQLite with real crawl records. The pre-Spec-002 backup exists, and a fresh SQLite online backup must be taken outside the repository before any Spec 003 migration.

## Proposed architecture

Use Django models as the durable coordination point. Add a singleton `CrawlControl`; extend `CrawlRun` with profile, lifecycle state, requesting user, PID/process metadata, heartbeat, counters and append-only plain-language events; persist four profile records/options; add schedule, scope/version, and URL-submission records; add `source` to `CrawlTarget` and split legacy `host` targets into `host_profile` or `host_calendar`. Classify by matching `CrawlTarget.luma_id` to `Host.luma_id` and using `Host.kind` first, then by an unambiguous URL shape. Preserve every target row and relationship. Any unresolved rows must be printed by the migration and listed in `STATUS.md`; stop for the owner's decision if any exist rather than silently assigning a kind.

Launch one detached `crawl_luma` process per run using `subprocess.Popen` from a short web request. On Linux/WSL use `start_new_session=True`; on Windows use the detached-process creation flags. The parent web worker does not own the crawl lifetime. Enforce one active run in the database with a conditional unique constraint on an active-run slot, in addition to an atomic start service. Test the race by attempting two active starts. The spider updates the run heartbeat and checks control before every target claim; pause lets in-flight requests finish and stop drains cleanly. The `run_scheduler` loop checks dead processes and marks stale/dead runs failed within two minutes, and writes its own heartbeat for Spec 007 Health. Development starts the scheduler by hand with `python manage.py run_scheduler`; systemd supervises it on the server. Do not add cron, Celery, or Redis. PID checks must be defensive against PID reuse; heartbeat age and process identity are both considered.

Enable SQLite WAL mode and a busy timeout in settings while SQLite is in use. Verify two independent processes can write concurrently without `database is locked`; move to Postgres in Spec 007. Add a server-configured hard maximum request rate. Persisted UI rate changes are clamped to that value; Admin alone can edit request-rate settings.

Typed submissions use the shared URL canonicalizer and an explicit type classifier. Validate each row independently, report line numbers, and queue valid rows at top priority. Duplicate re-crawl is an explicit user choice and resets eligible target state without creating duplicate canonical URLs. Parser-detected mismatches remain visible as `type_mismatch` and do not create an incorrectly typed target.

Repeated block/challenge handling will signal the control state and stop target claims; proxy retry/failover must never run after such a signal. The existing global rate ceiling remains authoritative across direct and proxy requests. Run pages use HTMX polling at five-second intervals and scoped views using `can()`.

## Work order and test-first checkpoints

1. Add test-first migration and database tests for host target classification/count preservation, conditional single-active-run enforcement, and two-process SQLite writes. Inspect proxy import/middleware against the crawler-spec rules and record every difference before editing it.
2. Take an online SQLite backup outside the repository, verify `integrity_check`, and record path and hash. Prove the forward and reverse migration on disposable copies before touching active SQLite. Add `source`, the host-kind split, and the minimal run fields/active-slot constraint needed to enforce single-run concurrency. Print ambiguous target IDs and URLs; record them in `STATUS.md` and stop for owner direction if found.
3. Add process lifecycle service and commands. Test single active run, detached process launch, pause/resume/stop, dead-process watchdog, heartbeat, scheduler claims, timezone preview, and maximum runtime with mocked process/clock dependencies.
4. Add scope and typed URL services/forms/views. Test each declared type, canonicalization, duplicates, re-crawl, bulk partial errors, mismatch handling, authorization, and audit events.
5. Add Runs, Run detail, Schedules, Scope, Submit URLs, and Queue pages. Verify 5-second polling and role-specific access.
6. Add block response stop behavior, Admin email notices, and run-end report emails using the configurable Django email backend. Tests use locmem/console backends and mock HTTP only.
7. Implement proxy CSV parsing/import, filtering, scoring, switch, and management UI last. First record every difference between existing proxy import/middleware and crawler-spec behavior. Proxies remain off by default. Test that transparent, SOCKS4, and SOCKS5 rows are skipped; elite/anonymous HTTP/HTTPS rows are imported; block signals do not trigger failover; and aggregate request rate stays under the same ceiling.
8. Run `scripts/verify.sh`, `manage.py check`, `makemigrations --check --dry-run`, fresh migration and scratch migration/restore proofs. Record exact outputs, row counts, and backup path in `STATUS.md`; update `DEVIATIONS.md` if source/implementation conflicts arise; commit in requirement-labeled small steps.

## Data safety and rollback

Before migrations, use SQLite online backup to a timestamped location outside the repository and verify hash, table count, and `integrity_check`. First apply forward migration on a disposable copy of that backup; compare CrawlTarget row counts and all non-host kinds, then prove reversal on another disposable copy. Migrate active SQLite only after those checks and the plan is approved. Roll back application code with Git and restore the verified backup if migration/application checks fail; retain the backup. Do not delete or overwrite the active DB during rollback.

No live crawl will run in Spec 003. Crawler behavior tests use saved fixtures and a local mock server. If a live smoke run appears necessary, stop and ask the owner first.

## Approval

Approved by the owner on 2026-11-17 with the process, portability, SQLite, permission, migration, proxy, and no-live-crawl decisions recorded above.
