# Spec 004 status

Status: in progress (started 2026-11-17)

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
