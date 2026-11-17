# Spec 004 status

Status: accepted by the owner on 2026-11-17; all tasks implemented and verified (2026-11-17).

## TASK-004-01

Live smoke capture completed before any sweep code.

- `https://luma.com/robots.txt` returned HTTP 200. It has only a Googlebot
  group; none of the routes this spec needs are disallowed. Full text is in
  `docs/luma_payloads.md`.
- Page fetches: event, calendar (`photo-walks`), user profile (`theayovira`),
  city (`new-delhi`), category (`discover/new-delhi/fitness`).
- A personal calendar `/calendar/cal-...` redirects to the owner profile, so
  personal calendars are swept through the JSON API.
- Paging calls: `/calendar/get-items` and `/user/profile/events-hosting`, both
  with `period=future|past`, `pagination_limit`, `pagination_cursor`; responses
  carry `entries`, `has_more`, `next_cursor`.
- No response was 403 or 429. Total dynamic requests stayed inside the
  20-request limit.
- Fixtures are sanitized in `tests/fixtures/live/`; no raw capture is committed.

Environment: Windows Python 3.12, no live crawl started.

## Final database work

Fresh online backup before the active-database migration:

- `C:\Users\farha\Documents\LumaCrawlerBackups\luma_crawler_20261117T101525Z_pre_spec004_migrations.sqlite3`
- SHA-256 `0becea18c98a0c8da48c4e18a15f57726f7afc825abc02317facedf152ff588f`
- `PRAGMA integrity_check` = `ok`
- Pre-migration counts: 71,099 targets, 2,765 hosts, 2,358 events.

Disposable forward/reverse/forward proof on a copy outside the repo:

- Forward applied `0011`, `0012`, `0013`; counts unchanged.
- Reverse to `0010` unapplied all three; counts unchanged, new columns absent,
  integrity `ok`.
- Forward again re-applied all three; counts unchanged.

Active database migration: `0011`–`0013` applied successfully.

Host sweep targets:

- Dry run: 2,765 hosts, 2,765 profile routes planned, 2,324 missing,
  441 already present. No rows created.
- `--apply`: created 2,324 targets.
- Second `--apply`: created 0 (idempotent).
- Post-apply: 73,423 targets, 4,630 `host_profile`, 0 `host_calendar`
  (personal calendars are discovered during the first sweep).

No crawl was started. The owner starts the first real sweep from the UI.

## Verification

`PYTHON_BIN=python bash scripts/verify.sh` — all checks passed; 218 tests.

Commit history for this spec:

- `46ef43b` REQ-004-01 payloads and field paths
- `d9c523b` REQ-004-02 classifier
- `f9469c9` REQ-004-03/04/08 sweeps, paging, merge
- `823aa6e` REQ-004-05 enqueue command
- `11edffe` REQ-004-06 completeness and retry
- `6d45435` REQ-004-07 provenance and host roles
- `87878ff` REQ-004-09 partial detail queueing
- `d22711c` REQ-004-10 opt-out and exclusion
- `41c3492` REQ-004-12 Events/Hosts pages and exports
- `956bb48` REQ-004-13 Data quality page
- final documentation commit for this task
