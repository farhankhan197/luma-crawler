# Spec 004 implementation plan

Status: approved by owner pre-authorisation (2026-11-17)

## Source alignment

Follows Spec 004 in `docs/spec-driven-plan.md`, the host-sweep rules in
`docs/crawler-spec.md`, and the Events, Hosts, Host detail and Data quality
pages in `docs/platform-plan.md`. Payload facts come from the live captures
recorded in `docs/luma_payloads.md`.

## Capture findings

- `robots.txt` has only a Googlebot group and does not disallow any route this
  spec needs. It does advertise `https://sitemap.luma.com/sitemap.xml`.
- Calendar pages use `initialData.kind = "calendar"`, with metadata under
  `data.calendar` and an upcoming list under `data.upcoming`.
- Profile pages expose only `initialData.user`, counts and join date.
- Both routes page through JSON APIs with `pagination_limit` and
  `pagination_cursor`, returning `entries`, `has_more` and `next_cursor`.
- Personal calendar HTML redirects to the owner profile; personal calendars must
  be swept through `/calendar/get-items`.

## Architecture decisions

- Keep the persistent frontier in `CrawlTarget`. Add `host_calendar` targets for
  every known or discovered calendar and `host_profile` targets for people.
- Sweep both periods (`future`, `past`) per route, one chained API request per
  page. The HTML fetch only supplies profile metadata; list data comes from the
  API so it is identical for both routes and is cursor-paged.
- Store a partial `Event` from each list entry, set `is_partial`, and queue its
  event detail target. Detail parsing clears `is_partial`.
- Merge on `Event.luma_id`; `EventHost.update_or_create` makes host links a
  union. `discovered_via` is set on first sight and never overwritten.
- Track route completion on the host. A route that errors leaves its completion
  timestamp empty, sets `past_events_complete` false, and enqueues a fresh sweep
  target. A clean final page sets the timestamp and recomputes the flag.
- A user host may link to a personal calendar via `personal_calendar` so both
  routes can be required for completeness.
- Scope filtering stays at the frontier claim and event acceptance boundaries,
  using the persisted `CrawlScope`.
- The data-quality fix actions are small audited services: re-run the existing
  description and geocoding commands, normalise or deduplicate targets, and
  enqueue unswept hosts. No network is performed by the page itself.

## Work order

1. Capture fixtures and write `docs/luma_payloads.md`.
2. Add the JSON-shape classifier with fixture tests.
3. Add calendar and profile sweep parsers and spider handlers.
4. Add `enqueue_host_sweeps` with dry-run and idempotent apply.
5. Add host completion fields and retry behaviour.
6. Add provenance, host roles and co-host enqueueing.
7. Add partial-record flagging and detail queueing.
8. Add `exclude_host` and opt-out fields.
9. Confirm content hash and change-only snapshots.
10. Add Events, Event detail, Hosts and Host detail pages, filters, exports and
    Re-sweep actions.
11. Add the Data quality page and fix actions.
12. Verify, run `enqueue_host_sweeps` dry run then `--apply` on the real DB, and
    record evidence.

## Data safety

Take a fresh SQLite online backup outside the repository before migrations,
prove forward and reverse on disposable copies, then migrate the active
database. The target command is additive only. No crawl is started.

## Approval

Pre-approved by the owner on 2026-11-17 for active migrations after backup and
disposable proof, `enqueue_host_sweeps --apply`, and at most 20 live smoke
fetches. The owner starts the first real sweep from the UI.
