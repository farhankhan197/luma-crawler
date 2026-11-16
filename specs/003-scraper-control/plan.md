# Spec 003 implementation plan

Status: proposed; waiting for owner approval before implementation

## Source alignment

This plan follows Spec 003 in `docs/spec-driven-plan.md`, the Scraper scheduling and run control section and Scraper page table in `docs/platform-plan.md`, and the crawl frontier, target model, polite-rate and proxy rules in `docs/crawler-spec.md`. It delivers Runs, Run detail, Schedules, Scope, Submit URLs, Queue, and Proxies. Host sweep behavior remains in Spec 004.

No requirement differences are identified. The UI role access follows the accepted Spec 002 permission matrix: Admin and Scraper Operator for run controls, schedules, scope, and queue; Page Manager also submits URLs; only Admin manages proxies. Scope/rate-limit changes that the UI allows are Admin-only as required by the platform plan.

## Existing implementation findings

- `CrawlTarget` currently has a single `host` kind and has no `source` field.
- `CrawlRun` currently stores start/finish timestamps and JSON stats only. `crawl_luma` creates a run then blocks while `subprocess.run` executes Scrapy.
- The spider already checks for a disabled/blocked control state around scheduling and claims; these hooks need inspection and adaptation to the required singleton control/run lifecycle.
- India filtering is present in seeding and spider paths. Scope changes need a shared, persisted configuration used at discovery boundaries, preserving India as the initial selection.
- A proxy model and middleware already exist. The crawler spec requires `load_proxies` to retain only elite/anonymous HTTP/HTTPS rows, dropping transparent anonymity and skipping SOCKS4/SOCKS5. Compare current import and middleware behavior against that rule before implementation. Proxy behavior will be implemented last.
- The active database is SQLite with real crawl records. The pre-Spec-002 backup exists, and a fresh SQLite online backup must be taken outside the repository before any Spec 003 migration.

## Proposed architecture

Use Django models as the durable coordination point. Add a singleton `CrawlControl`; extend `CrawlRun` with profile, lifecycle state, requesting user, PID/process metadata, heartbeat, counters and append-only plain-language events; persist four profile records/options; add schedule, scope/version, and URL-submission records; add `source` to `CrawlTarget` and split legacy `host` targets into `host_profile` or `host_calendar` using the URL shape. Preserve row counts and all target relationships during migration.

Recommended process model: launch one detached `crawl_luma` process per run using `subprocess.Popen` from a short web request after an atomic active-run claim. The parent web worker does not own the crawl lifetime. The spider updates the run heartbeat and checks control before every target claim; pause lets in-flight requests finish, stop drains cleanly, and a watchdog marks stale/dead processes failed within two minutes. A single `run_scheduler` loop claims due schedules transactionally and can be supervised by systemd. This avoids introducing Celery/Redis and aligns with the approved requirement to execute crawls as separate OS processes. PID checks must be defensive against PID reuse; heartbeat age and process identity are both considered.

Typed submissions use the shared URL canonicalizer and an explicit type classifier. Validate each row independently, report line numbers, and queue valid rows at top priority. Duplicate re-crawl is an explicit user choice and resets eligible target state without creating duplicate canonical URLs. Parser-detected mismatches remain visible as `type_mismatch` and do not create an incorrectly typed target.

Repeated block/challenge handling will signal the control state and stop target claims; proxy retry/failover must never run after such a signal. The existing global rate ceiling remains authoritative across direct and proxy requests. Run pages use HTMX polling at five-second intervals and scoped views using `can()`.

## Work order and test-first checkpoints

1. Add acceptance tests for URL access policy, role boundaries, and a migration preserving every old host target; confirm test counts and backup current DB.
2. Add models and reversible migrations for run/control/profile/schedule/scope/submission data, `CrawlTarget.source`, and the host-kind split. Test on an empty database and scratch copy before migrating active SQLite.
3. Add process lifecycle service and commands. Test single active run, detached process launch, pause/resume/stop, dead-process watchdog, heartbeat, scheduler claims, timezone preview, and maximum runtime with mocked process/clock dependencies.
4. Add scope and typed URL services/forms/views. Test each declared type, canonicalization, duplicates, re-crawl, bulk partial errors, mismatch handling, authorization, and audit events.
5. Add Runs, Run detail, Schedules, Scope, Submit URLs, and Queue pages. Verify 5-second polling and role-specific access.
6. Add block response stop behavior, Admin email notices, and run-end report emails using the configurable Django email backend. Tests use locmem/console backends and mock HTTP only.
7. Implement proxy CSV parsing/import, filtering, scoring, switch, and management UI last. Test that transparent, SOCKS4, and SOCKS5 rows are skipped; elite/anonymous HTTP/HTTPS rows are imported; block signals do not trigger failover; and aggregate request rate stays under the same ceiling.
8. Run `scripts/verify.sh`, `manage.py check`, `makemigrations --check --dry-run`, fresh migration and scratch migration/restore proofs. Record exact outputs, row counts, and backup path in `STATUS.md`; update `DEVIATIONS.md` if source/implementation conflicts arise; commit in requirement-labeled small steps.

## Data safety and rollback

Before migrations, use SQLite online backup to a timestamped location outside the repository and verify hash, table count, and `integrity_check`. First apply forward migration on a disposable copy of that backup; compare CrawlTarget row counts and all non-host kinds, then prove reversal on another disposable copy. Migrate active SQLite only after those checks and the plan is approved. Roll back application code with Git and restore the verified backup if migration/application checks fail; retain the backup. Do not delete or overwrite the active DB during rollback.

No test or implementation step will run a full live crawl. Crawler behavior tests use saved fixtures and a local mock server. Any live smoke run remains capped at 20 pages and requires the explicit approval required by the project plan.

## Approval needed

1. Confirm the recommended detached subprocess + systemd scheduler process model, or name the queue system you prefer.
2. Approve this model/migration/process plan before implementation, as required by the project workflow.
