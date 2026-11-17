# Spec 004 deviations

- robots.txt has no `User-agent: *` group, only a Googlebot group. None of the
  required routes are disallowed, so crawling continues under the normal polite
  settings. The document also advertises `https://sitemap.luma.com/sitemap.xml`,
  contrary to the earlier research note; this spec does not use the sitemap.
- Personal calendar HTML (`/calendar/<cal-id>`) redirects to the owner profile.
  Personal calendars are therefore swept through the calendar JSON API instead
  of fetching that HTML route.
- Category paging parameters were read from the page bundle, but the category
  page already supplied 15 events and the spec's paging requirement covers the
  two host routes, so category paging was not exercised live.
- The owner did not name specific hosts for the smoke fetches, so hosts were
  selected from the existing database as allowed by the spec's open question.
- **Host role labels.** Luma's list payload does not label roles. The event
  creator (`event.user_api_id` or the calendar's `personal_user_api_id`) is
  recorded as `creator`; every other listed host is `co-host`. Existing
  `EventHost` rows keep the stronger role when routes disagree.
- **Completion is per route.** A user host is complete only after its profile
  past list ends cleanly; a personal-calendar owner also needs the calendar
  past list. Calendar hosts need only their calendar route. A failed past-page
  request clears that route timestamp, sets the flag false, and requeues the
  host target at priority 90 before any ordinary re-crawl.
- **Empty profiles.** Hosts without a slug or personal calendar still get a
  synthetic `/user/<luma_id>` target so both routes can be attempted.
- **Partial records.** List entries cannot prove a description is empty, so a
  partial record keeps any existing description and hash. The detail fetch
  clears `is_partial` and writes the confirmed description status.
- **Data quality fix buttons.** Buttons run the existing management commands
  from the web process: `retry_blank_descriptions --limit 7 --apply`,
  `clean_targets --apply`, `enqueue_host_sweeps --apply`, and
  `geocode_india_events`. The blank-description retry makes live requests and
  is bounded by the Spec 001 limit; geocoding does nothing while
  `GEOCODER_PROVIDER=none`. Loading the page itself performs no network calls.
  The page uses `run_scraper`, so only Admin and Scraper Operator see it.
- **Dependency.** `openpyxl>=3.1,<4` was added to `requirements.txt` for the
  Excel export.
- **Export memory.** CSV streams through `StreamingHttpResponse`. Excel is a
  write-only `openpyxl` workbook saved to a temporary file and returned with
  `FileResponse`, so rows are never all held in Python memory.

## Pending decisions

- The first real host sweep is started by the owner from the UI; this work did
  not start a crawl.

## Owner acceptance

Accepted on 2026-11-17 after review. Spec 004 is on `main`; no merge was needed.
