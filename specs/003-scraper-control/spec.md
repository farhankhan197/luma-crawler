# Spec 003: Scraper control, schedules, and manual URLs

Status: complete (plan approved 2026-11-17; verified 2026-11-17)
Depends on: 002-accounts-roles
Sources: `docs/spec-driven-plan.md` (unchanged), `docs/crawler-spec.md`, `docs/platform-plan.md`

## Goal

Let authorized non-programmers control, schedule, and monitor polite Luma crawls, adjust crawl scope, submit typed URLs, and manage the frontier from the platform UI.

## Requirements

- REQ-003-01 A one-row CrawlControl (state of running, paused or stopped, plus pause_reason and updated_at) must exist, and the spider must read it every idle cycle and before claiming targets.
- REQ-003-02 CrawlRun must be extended with profile, status (queued, running, paused, completed, failed, stopped), started_by, a heartbeat time, counters and a list of plain-language events.
- REQ-003-03 Four run profiles must exist as data: Full sweep, Quick refresh (the existing event_pages mode), Host catch-up and Manual queue, each mapped to crawl_luma options.
- REQ-003-04 Starting a run from the UI must launch crawl_luma as a separate operating-system process, never inside a web request, and a second run must be refused while one is active.
- REQ-003-05 Pause must stop new targets being claimed while in-flight requests finish, Stop must end the process cleanly, and a run whose process has died must be marked failed within two minutes using the heartbeat.
- REQ-003-06 A Schedule model and a run_scheduler command must start profile runs at their due times in the schedule's time zone, skip with a logged reason if a run is active, and the UI must show the next five run times.
- REQ-003-07 A CrawlScope setting (countries, cities, categories) must replace the hard-coded India limit, default to today's behaviour, and keep a version history with each change audit-logged.
- REQ-003-08 UrlSubmission must accept a declared type (Event, Calendar, User profile, City or Category), one at a time or in bulk (type,url lines or a CSV), with validation, canonicalisation, duplicate detection with a re-crawl option, top priority, per-line error messages, and a type_mismatch status when the parser's detected type disagrees.
- REQ-003-09 CrawlTarget.kind must replace host with host_profile and host_calendar, and gain source (seed, discovered, manual). Existing rows must migrate without loss.
- REQ-003-10 A Queue page must list targets with filters and offer Retry, Cancel and Bump priority, each audit-logged.
- REQ-003-11 Repeated 403, 429 or challenge responses must pause the whole run with the reason stored in CrawlControl and an email to Admin, and must never trigger a retry through another proxy.
- REQ-003-12 The proxy pieces from the crawler spec (CSV import with the transparent and SOCKS filters, scoring, middleware, an on or off switch, a management page) must be built last in this spec, and the global request rate must be unchanged with proxies on.
- REQ-003-13 The Run detail page must show live progress by polling every 5 seconds, and a run report must be emailed to Admin and Scraper Operators when a run ends.

## Acceptance criteria

- AC-003-01 (REQ-003-01, 05): Given a running crawl against a mock server, when Pause is pressed, then no new target is claimed within one idle cycle, and Resume continues it.
- AC-003-02 (REQ-003-04): Given an active run, when Start now is pressed again, then it is refused with a plain message and no second process starts.
- AC-003-03 (REQ-003-05): Given a run whose process is killed, when two minutes pass, then its status is failed and an event is logged.
- AC-003-04 (REQ-003-06): Given a Tuesday 02:00 IST schedule and a clock set to that time, when the scheduler ticks, then one run starts; given an active run, then it logs a skip.
- AC-003-05 (REQ-003-07): Given a scope changed to one city, when a mock crawl runs, then targets outside it are not created; the change appears in the audit log.
- AC-003-06 (REQ-003-08): Given one of each of the five types, when submitted, then each becomes the matching target kind at top priority; a calendar URL declared as Event ends type_mismatch with no rows written.
- AC-003-07 (REQ-003-08): Given a bulk paste with one malformed line, when submitted, then valid lines are queued and the bad line is reported by number.
- AC-003-08 (REQ-003-09): Given existing host targets, when the migration runs, then each becomes host_profile or host_calendar by its URL, and the count is unchanged.
- AC-003-09 (REQ-003-11): Given a mock server returning 429, when the crawl hits it repeatedly, then the run pauses, Home shows the reason, and the proxy used has not been swapped to retry.
- AC-003-10 (REQ-003-12): Given proxies on and a mock server logging request times, when a run completes, then the overall request rate never exceeded the configured ceiling.

## Out of scope

Host sweeps themselves (Spec 004), categories and routing, Instagram publishing, and any increase to the crawler's overall request rate.

## Touches

`lumacrawl/models.py` and migrations, `crawl_luma`, `crawler/spiders/luma.py`, `crawler/middlewares.py`, a new `run_scheduler` command, scraper views/templates, and tests.

## Open question

Resolved 2026-11-17: the owner approved a detached operating-system subprocess per run, with `run_scheduler` run manually in development and supervised by systemd on the server. No queue system was introduced.
