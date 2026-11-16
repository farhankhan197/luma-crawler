# Spec 001: Baseline, safety and cleanup

Status: draft  
Depends on: Phase 0 audit

Source: supplied Spec-Driven Development Plan, Spec 001. Requirements and acceptance criteria are to be implemented as written there; the full supplied plan is preserved in the attachment and has not yet been exported into `docs/`.

## Goal

Make the existing project safe to build on: nothing can publish by accident, existing data issues are handled without loss, and tests protect the working parsers.

## Requirements

- REQ-001-01 Document a database backup script and test restoring its output on a scratch database.
- REQ-001-02 Disable the legacy Instagram publisher command and remove its WSL cron entry.
- REQ-001-03 Preserve all 53 scheduled posts in a non-publishable status and save their original IDs.
- REQ-001-04 Set up pytest and pytest-django; provide `scripts/verify.sh` for tests, Django checks, migration checks, and lint.
- REQ-001-05 Add saved fixtures for long-description and empty-description event pages, host profile, calendar, and city pages; test parsers against them.
- REQ-001-06 Use one CrawlTarget URL canonicalisation function everywhere targets are created.
- REQ-001-07 Add a dry-run-by-default `clean_targets` command that reports malformed/duplicate targets and merges on explicit apply without losing event links.
- REQ-001-08 Add Event `description_status` (`present`, `blank`, `confirmed_empty`) and a polite retry command for blank descriptions.
- REQ-001-09 Route geocoding through `GEOCODER_PROVIDER` (default `none`) and enforce Nominatim's stated User-Agent, one request/second, and cache; save nothing when provider is `none`.
- REQ-001-10 Regenerate event and host CSVs with run-date filenames and row counts matching the database.
- REQ-001-11 Ignore `.env`, list variable names in `.env.example`, and fail a check if token-like strings occur in tracked files.

## Acceptance criteria

- AC-001-01 Backup restore reproduces row counts per table.
- AC-001-02 Publisher refuses all invocations with a clear nonzero exit, and WSL crontab has no publisher entry.
- AC-001-03 All 53 rows remain, none publishable, and every original ID is recorded.
- AC-001-04 Verification script passes; the long-description fixture retains every paragraph and list item.
- AC-001-05 URL variants canonicalise identically; dry-run changes no rows; apply merges duplicates without losing links.
- AC-001-06 Each of the seven blank India events becomes `present` or `confirmed_empty` with the check recorded.
- AC-001-07 Provider `none` causes no network request or saved geocode; mocked 403 stops and saves nothing.
- AC-001-08 Exports match database row counts and required columns.
- AC-001-09 Fake-token fixture fails secret check and real repository passes.

## Out of scope

Any UI and any Instagram changes beyond disabling the old publisher.

## Open questions

- Confirm preservation of the 53 posts as drafts (deletion is not recommended and none were deleted).
- Confirm permission to edit the WSL crontab to remove the publisher entry.
- Supply the crawler spec and platform plan referenced by the operating instructions.
