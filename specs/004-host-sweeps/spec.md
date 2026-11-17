# Spec 004: Host sweeps and data quality

Status: in progress (started 2026-11-17)
Depends on: 003-scraper-control
Sources: `docs/spec-driven-plan.md`, `docs/crawler-spec.md`, `docs/platform-plan.md`, `docs/luma_payloads.md`

## Goal

For every host the crawler has found, collect all their events, past and
upcoming, through both the calendar route and the user-profile route, know
whether each host's sweep is complete, and let people browse and fix the data.

## Requirements

- REQ-004-01 Capture at most 20 live pages, one of each type plus the paging
  calls needed for both host routes; save sanitized fixtures and document every
  event field path and the paging parameters in `docs/luma_payloads.md`.
- REQ-004-02 Classify event, calendar, profile, city and category from JSON
  shape, with tests on the fixtures.
- REQ-004-03 Page a `host_calendar` target through every upcoming and past event
  until no more are returned, upsert them, and enqueue unseen events.
- REQ-004-04 Page a `host_profile` target the same way, and enqueue a
  `host_calendar` target when a personal calendar is revealed.
- REQ-004-05 `enqueue_host_sweeps` creates the right sweep targets for all
  existing hosts, dry run by default, idempotent with `--apply`.
- REQ-004-06 Host gains `profile_swept_at`, `calendar_swept_at` and
  `past_events_complete`, true only after a route reaches its last page without
  error; incomplete hosts are retried before any re-crawl.
- REQ-004-07 `Event.discovered_via` records calendar, profile, discover or
  manual; every listed host gets an `EventHost` role; new co-hosts become hosts
  with sweep targets inside crawl scope.
- REQ-004-08 Events found through both routes merge on `luma_id` with no
  duplicates and the union of host links.
- REQ-004-09 A partial list record is flagged and its event page queued; the
  flag clears after the detail fetch.
- REQ-004-10 Host gains `opted_out`, `opted_out_at` and `opt_out_reason`;
  `exclude_host` clears profile fields and blocks re-collection.
- REQ-004-11 Event `content_hash` and change-only `EventSnapshot` exist.
- REQ-004-12 Events, Event detail, Hosts and Host detail pages with filters,
  search, streamed CSV and Excel export, sweep status and role-gated Re-sweep.
- REQ-004-13 Data quality page lists missing descriptions, malformed or
  duplicate targets, unswept hosts and missing coordinates, each with a working
  fix action.

## Acceptance criteria

See `docs/spec-driven-plan.md` AC-004-01 through AC-004-10.

## Out of scope

Guest lists and attendee data, categories, routing, Instagram.

## Open question

Resolved 2026-11-17: the owner did not name hosts, so the agent selected them
from the existing database. Live smoke fetches stayed within the 20-request
limit and produced no 403 or 429.
