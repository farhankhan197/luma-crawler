Spec-Driven Development Plan: Luma Promotion Platform
Nov 16, 2026 · @Farhan Ahmad Khan
Hand this to the coding agent together with the crawler spec and the platform plan, exported into the repository's docs/ folder. The agent works through eight specs in order, each with numbered requirements and testable acceptance criteria, starting from the project's current state, and may not publish to a live Instagram page until spec 008.
Operating rules for the agent
The project already exists and already holds real data, so this is an upgrade of a working system, not a new build. The agent changes it in small, verified steps, and the specs in this document are the source of truth.
Workflow for every spec
1.  Read the spec, plus the sections of the crawler spec and platform plan that it names.
2.  Inspect the real code and database for the area before changing anything. Do not assume the code matches the status notes.
3.  Write the acceptance tests first and watch them fail for the right reason.
4.  Implement the smallest change that makes them pass.
5.  Verify with the test suite, manage.py check, and makemigrations --check --dry-run. Paste the command output into the task report.
6.  Record what changed in specs/<id>/STATUS.md, with any deviation from the spec.
7.  Commit in small steps, each with the requirement IDs it covers.
If the code and a spec disagree, the agent stops and writes the conflict in specs/<id>/DEVIATIONS.md instead of quietly changing either. Changing a requirement or acceptance criterion needs the owner's agreement.
Non-negotiables
1.  No live Instagram publishing before spec 008 is accepted and the owner says so in writing. Until then the publisher runs in Practice mode and writes to a log only.
2.  Instagram access is through Meta's official API only. No headless-browser logins, no scripted Instagram sessions.
3.  A post is published only if it has an approval record from an authorised person.
4.  Secrets live in environment variables or encrypted columns. They never appear in the repository, logs, CSV exports, error pages or the UI.
5.  The crawler stays polite: ROBOTSTXT_OBEY, AutoThrottle, a global rate ceiling, a truthful User-Agent, and a pause on repeated 403 or 429. Proxies never raise the overall request rate and are never used to get around a block. No CAPTCHA solving.
6.  Public data only. No guest lists, no logins to Luma. Hosts who opt out are excluded everywhere.
7.  Anything destructive (a migration that drops or rewrites data, deleting rows or files) needs a database backup taken first, and is reported.
8.  Tests use saved fixtures and a local mock server. The only live Luma runs are small smoke runs, capped at --max-pages 20. A full crawl needs the owner's go-ahead.
9.  Everything must run both under WSL on the owner's machine and on a Linux server. No hard-coded Windows paths.
Stop and ask the owner when
• a requirement is ambiguous or two requirements conflict;
• a step would delete data, spend money, or publish anything outside the system;
• credentials, API keys or a Meta app are needed;
• Luma's real payloads differ materially from the saved fixtures;
• the same test still fails after two honest attempts to fix it;
• the work would change an acceptance criterion.
Starting point
This is what the owner's status note of 16 November says exists, in the repository luma_crawler. The agent treats every figure as a claim to verify, not a fact, and records what it actually finds.
Area
State according to the status note
Crawler
Django plus Scrapy, discovery limited to India, an event_pages mode that recrawls known event pages
Events
204 active India events; 197 with descriptions and 7 blank; the description parser reads .spark-content[dir=auto] with structured data as fallback; one 404 and one duplicate in the last recrawl; some malformed duplicate targets saved
Hosts
257 related hosts, 256 profiles crawled, 336 event-to-host links, 203 of 204 events with at least one host, 106 hosts with an Instagram link or handle (unverified)
Exports
CSVs for events and hosts dated 15 November, so possibly stale
Geocoding
Command geocode_india_events and migration 0005_event_geocoding exist; the public Nominatim server returned HTTP 403, so nothing was saved. Luma gives addresses for 147 events and no venue names
Instagram
An InstagramPost queue holding 53 scheduled posts, a publisher command, and a WSL cron entry running it every 15 minutes. .env has no Instagram account ID or token, so nothing can publish yet. No tagging support, no verified handles, no pilot
Checks
manage.py check and a migration dry run have passed. No tests have been run
Not mentioned anywhere in the status note, so assumed absent: a web UI, user accounts and roles, an approval step, category routing, schedules editable outside cron, host sweeps by both the calendar and profile routes with completeness tracking, and manual URL submission. The status note also does not say which database is in use.
The main hazard. The old publisher has no approval step. The moment someone adds Instagram credentials to .env, the 53 queued posts would go out. Spec 001 removes that risk before anything else.
Phase 0 audit (the agent's first task, changing nothing)
1.  Take a full database backup (a dump for Postgres, or a copy of the file for SQLite) and store it outside the repository.
2.  Run git status and git log --oneline -20, and note any uncommitted work.
3.  Run python manage.py showmigrations, check and makemigrations --check --dry-run; record the database engine and size.
4.  Count rows per model, CrawlTarget rows by status and kind, and events by description present or blank.
5.  List the malformed or duplicate CrawlTarget URLs, and list the events with blank descriptions.
6.  Show the cron entry (crontab -l in WSL) and the last 50 lines of its log; list the names, not the values, of the keys in .env.
7.  Re-run the CSV export to a temporary folder and compare its row counts with the database.
8.  Write everything to docs/baseline.md, with a table comparing each figure in the status note with what was found, and flag every difference.
The audit is complete when docs/baseline.md exists and the owner has read it. No later spec starts before that.
Spec framework
The agent creates this structure in the repository during task 001 and keeps it up to date. The three earlier documents go into docs/ as Markdown exports.
luma_crawler/
  docs/
    crawler-spec.md          # export of the crawler spec
    platform-plan.md         # export of the platform plan
    spec-driven-plan.md      # this document
    baseline.md              # written by the Phase 0 audit
    luma_payloads.md         # real Luma field paths, written in spec 004
  specs/
    000-constitution.md      # the non-negotiables, copied from this document
    001-baseline-safety/
      spec.md                # requirements and acceptance criteria
      plan.md                # the agent's technical approach, written before coding
      tasks.md               # ordered tasks, ticked off as done
      STATUS.md              # what is done, with evidence
      DEVIATIONS.md          # conflicts and changes needing owner approval
    002-accounts-roles/  ...
  scripts/verify.sh          # tests, check, migration check, lint in one command
  tests/                     # pytest and pytest-django, fixtures under tests/fixtures/
IDs. Requirements are REQ-001-03 (spec 001, requirement 3). Acceptance criteria are AC-001-03, tasks are TASK-001-03. Every test names the AC it proves in its docstring, and every commit message lists the requirement IDs it covers, for example REQ-001-02, REQ-001-04: disable legacy cron publisher.
Spec template
# Spec NNN: <title>
Status: draft | in progress | accepted
Depends on: <spec ids>

## Goal
One paragraph: the outcome and who benefits.

## Requirements
- REQ-NNN-01 ... (each one testable, one sentence, uses "must")

## Acceptance criteria
- AC-NNN-01 (covers REQ-NNN-01): Given ..., when ..., then ...

## Out of scope
- Things that look related but are not done here.

## Touches
- Models, commands, spiders, views and templates expected to change.

## Open questions
- Anything the agent must ask the owner before coding.
Plan and task rules
• plan.md is written and read by the owner before coding starts on any spec that changes models or touches publishing. It covers the approach, the migrations, the risks and the rollback.
• Tasks are small: one behaviour, at most a few files, finishable and verifiable in one sitting. Each task states the requirement IDs, the files, the tests to add, and the command that proves it.
• A task is ticked only with evidence in STATUS.md: the command run and its result.
Definition of done for a spec
1.  Every AC has an automated test that passes, or a written manual check with a result for the few that cannot be automated.
2.  scripts/verify.sh passes: pytest, manage.py check, makemigrations --check --dry-run, and a linter.
3.  Migrations apply on a fresh database and on a copy of the current one, and reverse where the spec says they must.
4.  STATUS.md is complete and DEVIATIONS.md is empty or answered by the owner.
5.  No secret, token or personal data appears in the diff, logs or test fixtures. Fixtures from live pages are stripped of personal details that the tests do not need.
6.  The spec's status is set to accepted only by the owner.
Spec index
The specs are built in this order, and a spec starts only when the ones it depends on are accepted. Operations and hardening come before the live pilot on purpose: nothing real is published until backups, alerts and the emergency stop exist.
Spec
Title
Depends on
Outcome
UI pages delivered
001
Baseline, safety and cleanup
Phase 0 audit
A test suite exists, the legacy publisher is disabled, the 53 queued posts are made safe, bad targets and blank descriptions are handled, geocoding sits behind a provider setting
None
002
Accounts, roles and audit log
001
Sign-in, invitations, two-factor, global and page roles, audit log, the UI shell
Home, Users, Audit log, My account
003
Scraper control, schedules and manual URLs
002
Runs with Start, Pause, Resume and Stop, schedules stored in the database, scope settings, typed URL submission, queue view, proxy management
Runs, Run detail, Schedules, Scope, Submit URLs, Queue, Proxies
004
Host sweeps and data quality
003
Past and upcoming events from both the calendar route and the user-profile route for every host, completeness tracking, browsing of events and hosts, a data quality page
Events, Event detail, Hosts, Host detail, Data quality
005
Categories, routing and drafts
002, 004
Categories, rules with a Test button, routing decisions, Needs review, templates, image rendering, draft creation
Categories, Needs review, Routing rules, Templates, Blocklists and opt-outs
006
Approval, scheduling and Practice publishing
005
The post lifecycle, review queue, post editor, calendar, scheduler, pre-publish checks, a Practice-mode publisher
Pages, Page overview, Review queue, Post, Calendar, All posts, Schedule and limits, Team
007
Operations and hardening
006
Always-on deployment, backups with a tested restore, health page, alerts, emergency stop, secret handling, security review
Health, Backups, Notifications, System settings
008
Instagram connection and live pilot
007
Official API connection per page, token refresh, a small live pilot with the owner's go-ahead
Connection
009
Roll-out features
008
Verified-host tagging, bio-link pages, roundup carousels, analytics. Written after the pilot, once real results exist
Verify hosts, Bio-link page, Public events page, Analytics
The UI pages are described in full in the platform plan, under UI plan. Each spec delivers the pages in its row, so the UI grows with the features instead of arriving at the end.
Spec 001: Baseline, safety and cleanup
Goal. Make the existing project safe to build on: nothing can publish by accident, the data problems from the status note are handled, and a test suite exists to protect the parsers that already work.
Requirements
• REQ-001-01 A documented backup script must exist, and a restore of its output must be tested on a scratch database.
• REQ-001-02 The legacy Instagram publisher command must refuse to publish and exit with a clear message, and the WSL cron entry that runs it must be removed.
• REQ-001-03 The 53 scheduled InstagramPost rows must be moved to a status that no publisher selects, with none deleted, and their original IDs saved to a file.
• REQ-001-04 Pytest and pytest-django must be set up, with scripts/verify.sh running tests, manage.py check, the migration check and a linter.
• REQ-001-05 Saved fixtures must exist for an event page with a long list-style description, an event page with no description, a host profile, a calendar page and a city page, and parser tests must run against them.
• REQ-001-06 One canonicalisation function (lu.ma to luma.com, lower-case host, no query string, no trailing slash) must be used everywhere a CrawlTarget is created.
• REQ-001-07 A clean_targets command must find malformed and duplicate targets, merge them, and default to a dry run that only lists what it would change.
• REQ-001-08 Event must gain description_status (present, blank, confirmed_empty), and a retry_blank_descriptions command must re-fetch blank ones at the polite rate settings.
• REQ-001-09 Geocoding must go through a provider setting GEOCODER_PROVIDER (default none), the public Nominatim provider must follow its usage policy with a truthful User-Agent, a limit of one request a second and caching, and no geocoded value may be saved while the provider is none.
• REQ-001-10 The event and host exports must be regenerated from the database with the run date in the file name, and their row counts must match the database.
• REQ-001-11 .env must be git-ignored, .env.example must list every variable name without values, and a check must fail if a token-like string appears in a tracked file.
Acceptance criteria
AC
Covers
Given, when, then
AC-001-01
REQ-001-01
Given a populated database, when the backup script runs and the file is restored to a scratch database, then row counts per table match
AC-001-02
REQ-001-02
Given the old publisher command, when it is run with any arguments, then it publishes nothing, exits non-zero, and crontab -l shows no entry for it
AC-001-03
REQ-001-03
Given 53 scheduled posts, when the migration runs, then 53 rows exist, none has a publishable status, and the ID file lists all 53
AC-001-04
REQ-001-04, 05
Given a clean checkout, when scripts/verify.sh runs, then it passes, and the long-description fixture yields every paragraph and list item
AC-001-05
REQ-001-06, 07
Given variants such as lu.ma/abc/ and luma.com/abc?ref=x, when canonicalised, then one URL results; the dry run changes no rows and --apply merges duplicates without losing event links
AC-001-06
REQ-001-08
Given the 7 blank events, when the retry command finishes, then each is present or confirmed_empty, with the check recorded
AC-001-07
REQ-001-09
Given provider none, when the geocode command runs, then no network call is made and no value is saved; given a mocked 403, then the command stops and saves nothing
AC-001-08
REQ-001-10
Given the database, when the exports run, then CSV row counts equal the database counts and the columns match the status note
AC-001-09
REQ-001-11
Given a test file containing a fake token, when the secret check runs, then it fails; on the real repository it passes
Out of scope: any UI, and any Instagram change other than switching the old publisher off.
Touches: lumacrawl/models.py and a new migration (description_status, the legacy post status), crawler/parsers/, the crawl, export and geocode commands, new commands clean_targets and retry_blank_descriptions, scripts/, tests/.
Open questions for the owner: which database is in use; whether the 53 posts should be kept as drafts (the default) or deleted; whether the agent may edit the WSL crontab itself or should give the owner the exact command.
Spec 002: Accounts, roles and audit log
Goal. Only invited people can sign in, each sees and does only what their role allows on each Instagram page, and every sensitive action is recorded.
Requirements
• REQ-002-01 Every route must require sign-in except sign-in itself, invitation acceptance, static files and, later, the public events page.
• REQ-002-02 The global roles Admin and Scraper Operator must be Django groups, and a create_admin command must create the first Admin.
• REQ-002-03 A minimal InstagramPage model (name, slug, status defaulting to practice) and PageMembership (user, page, role of manager, approver, editor or viewer) must exist. Spec 006 extends the page model.
• REQ-002-04 One function, can(user, action, page), must decide every permission, driven by a permission table kept as data that matches the roles table in the platform plan.
• REQ-002-05 Invitations must be sent by email with a single-use, expiring link (7 days), the role chosen by the inviter, and the token stored only as a hash. There must be no public sign-up.
• REQ-002-06 Two-factor sign-in (TOTP, with recovery codes) must be required for Admin and Page Manager and optional for others.
• REQ-002-07 Five failed sign-ins in a row must lock that account for 15 minutes, and sessions must expire after a configurable idle time.
• REQ-002-08 An append-only AuditLog must record sign-ins, failed sign-ins, invitations, role changes, deactivations and 2FA resets, and no view, form or admin screen may edit or delete its rows.
• REQ-002-09 The UI shell must provide a left menu filtered by role, a page switcher, a notification bell placeholder, a user menu, breadcrumbs, a Home page with an empty "Needs your attention" inbox, and a layout that works on a phone.
• REQ-002-10 The pages Users (invite, change role, deactivate, reset 2FA), Audit log (filters by user, action, date and page) and My account (password, 2FA, active sessions) must exist, and deactivating a user must end their sessions at once.
• REQ-002-11 Django's built-in admin must move to /django-admin/, be limited to superusers, and show AuditLog and any credential fields read-only.
• REQ-002-12 An automated test must walk every URL pattern and fail if a view has neither a permission check nor an explicit public marker.
Acceptance criteria
AC
Covers
Given, when, then
AC-002-01
REQ-002-01, 12
Given an anonymous visitor, when they request any non-public route, then they are redirected to sign-in; the URL-walk test passes
AC-002-02
REQ-002-04
Given every role and action in the permission table, when can is called for own and other pages, then results match the table exactly (a parametrised test)
AC-002-03
REQ-002-03
Given an Approver on page A only, when they open page B's URLs, then each returns 403 and page B is absent from their menu and switcher
AC-002-04
REQ-002-05
Given an invitation, when the link is used twice or after 7 days, then the second use and the late use are rejected; the database holds no plain token
AC-002-05
REQ-002-06
Given a Page Manager without 2FA set up, when they sign in, then they are sent to 2FA setup before anything else
AC-002-06
REQ-002-07
Given five wrong passwords, when the sixth attempt uses the right password within 15 minutes, then it is refused, and an audit row exists for each failure
AC-002-07
REQ-002-08
Given any AuditLog row, when a delete or update is attempted through the ORM helpers, the admin or a view, then it fails
AC-002-08
REQ-002-10
Given a signed-in user who is deactivated by an Admin, when they next request any page, then they are signed out
AC-002-09
REQ-002-09
Given a 390 pixel wide screen, when Home loads, then the menu collapses and no horizontal scrolling appears
Out of scope: connecting Instagram accounts, page features beyond the minimal model, and choosing an email provider (console email is used in development).
Touches: a new accounts app, base templates and HTMX setup, the minimal InstagramPage model, settings (sessions, cookies, email), urls.py, tests/.
Open questions for the owner: which email service sends invitations, and the idle session length (the default is 12 hours).
Spec 003: Scraper control, schedules and manual URLs
Goal. A non-programmer can start, pause, resume, stop and schedule crawls, change what region is crawled, and add missed URLs with a declared type, all from the UI, without touching cron or the command line.
Requirements
• REQ-003-01 A one-row CrawlControl (state of running, paused or stopped, plus pause_reason and updated_at) must exist, and the spider must read it every idle cycle and before claiming targets.
• REQ-003-02 CrawlRun must be extended with profile, status (queued, running, paused, completed, failed, stopped), started_by, a heartbeat time, counters and a list of plain-language events.
• REQ-003-03 Four run profiles must exist as data: Full sweep, Quick refresh (the existing event_pages mode), Host catch-up and Manual queue, each mapped to crawl_luma options.
• REQ-003-04 Starting a run from the UI must launch crawl_luma as a separate operating-system process, never inside a web request, and a second run must be refused while one is active.
• REQ-003-05 Pause must stop new targets being claimed while in-flight requests finish, Stop must end the process cleanly, and a run whose process has died must be marked failed within two minutes using the heartbeat.
• REQ-003-06 A Schedule model and a run_scheduler command must start profile runs at their due times in the schedule's time zone, skip with a logged reason if a run is active, and the UI must show the next five run times.
• REQ-003-07 A CrawlScope setting (countries, cities, categories) must replace the hard-coded India limit, default to today's behaviour, and keep a version history with each change audit-logged.
• REQ-003-08 UrlSubmission must accept a declared type (Event, Calendar, User profile, City or Category), one at a time or in bulk (type,url lines or a CSV), with validation, canonicalisation, duplicate detection with a re-crawl option, top priority, per-line error messages, and a type_mismatch status when the parser's detected type disagrees.
• REQ-003-09 CrawlTarget.kind must replace host with host_profile and host_calendar, and gain source (seed, discovered, manual). Existing rows must migrate without loss.
• REQ-003-10 A Queue page must list targets with filters and offer Retry, Cancel and Bump priority, each audit-logged.
• REQ-003-11 Repeated 403, 429 or challenge responses must pause the whole run with the reason stored in CrawlControl and an email to Admin, and must never trigger a retry through another proxy.
• REQ-003-12 The proxy pieces from the crawler spec (CSV import with the transparent and SOCKS filters, scoring, middleware, an on or off switch, a management page) must be built last in this spec, and the global request rate must be unchanged with proxies on.
• REQ-003-13 The Run detail page must show live progress by polling every 5 seconds, and a run report must be emailed to Admin and Scraper Operators when a run ends.
Acceptance criteria
AC
Covers
Given, when, then
AC-003-01
REQ-003-01, 05
Given a running crawl against a mock server, when Pause is pressed, then no new target is claimed within one idle cycle, and Resume continues it
AC-003-02
REQ-003-04
Given an active run, when Start now is pressed again, then it is refused with a plain message and no second process starts
AC-003-03
REQ-003-05
Given a run whose process is killed, when two minutes pass, then its status is failed and an event is logged
AC-003-04
REQ-003-06
Given a Tuesday 02:00 IST schedule and a clock set to that time, when the scheduler ticks, then one run starts; given an active run, then it logs a skip
AC-003-05
REQ-003-07
Given a scope changed to one city, when a mock crawl runs, then targets outside it are not created; the change appears in the audit log
AC-003-06
REQ-003-08
Given one of each of the five types, when submitted, then each becomes the matching target kind at top priority; a calendar URL declared as Event ends type_mismatch with no rows written
AC-003-07
REQ-003-08
Given a bulk paste with one malformed line, when submitted, then valid lines are queued and the bad line is reported by number
AC-003-08
REQ-003-09
Given existing host targets, when the migration runs, then each becomes host_profile or host_calendar by its URL, and the count is unchanged
AC-003-09
REQ-003-11
Given a mock server returning 429, when the crawl hits it repeatedly, then the run pauses, Home shows the reason, and the proxy used has not been swapped to retry
AC-003-10
REQ-003-12
Given proxies on and a mock server logging request times, when a run completes, then the overall request rate never exceeded the configured ceiling
Out of scope: the host sweeps themselves (spec 004), categories and routing, Instagram.
Touches: lumacrawl/models.py and migrations, crawl_luma, crawler/spiders/luma.py, crawler/middlewares.py, a new run_scheduler command, views, templates and tests.
Open question for the owner: the plan is separate processes (a subprocess for runs and the scheduler under a service manager such as systemd on the server). Confirm this is acceptable, or name a queue system such as Celery that the owner prefers.
Spec 004: Host sweeps and data quality
Goal. For every host the crawler has found, collect all of their events, past and upcoming, through both the calendar route and the user-profile route, know whether each host's sweep is complete, and let people browse and fix the data.
Requirements
• REQ-004-01 Before any sweep code, the agent must run small live smoke fetches (at most 20 pages) of one real page of each type, save them as fixtures, and write docs/luma_payloads.md with the real field paths for event, calendar, user profile, city and category pages and the paginated discover API, including exactly how past events are paged on both routes and anything that could not be found.
• REQ-004-02 A page-type classifier must decide event, calendar, profile, city or category from the JSON shape, not the URL, with tests on the fixtures.
• REQ-004-03 A host_calendar target must page through every upcoming and past event of the calendar until no more are returned, upsert them, and enqueue unseen events.
• REQ-004-04 A host_profile target must do the same for events the person hosts, and when it reveals a personal calendar it must enqueue a host_calendar target.
• REQ-004-05 A command enqueue_host_sweeps must create the right sweep targets for all existing hosts, with a dry run by default.
• REQ-004-06 Host must gain profile_swept_at, calendar_swept_at and past_events_complete, and the flag must be true only when a route reached its last page without error. Hosts with the flag false must be retried before any re-crawl.
• REQ-004-07 Event.discovered_via (calendar, profile, discover, manual) must be recorded, every listed host must get an EventHost row with its role, and newly seen co-hosts must become Host rows with sweep targets, inside the crawl scope.
• REQ-004-08 Events found through both routes must merge on luma_id with no duplicates and the union of their host links.
• REQ-004-09 An event whose list record is partial must be flagged and have its event page queued, and the flag must clear after the detail fetch.
• REQ-004-10 Host must gain opted_out, opted_out_at and opt_out_reason, and an exclude_host command must clear a host's profile fields and block re-collection.
• REQ-004-11 A content_hash on Event and an EventSnapshot written only on change must exist, if the project does not already have them.
• REQ-004-12 The pages Events, Event detail, Hosts and Host detail must exist as in the platform plan, with filters, search, streamed CSV and Excel export, sweep status, and Re-sweep buttons for Admin and Scraper Operator.
• REQ-004-13 A Data quality page must list events with no description, malformed or duplicate targets, hosts never swept or incomplete, and events missing coordinates, each with a fix button that runs the matching command from spec 001 or this spec.
Acceptance criteria
AC
Covers
Given, when, then
AC-004-01
REQ-004-01
Given the finished payload document, when read, then every field in the event model maps to a real path or is marked absent, and the paging parameters for both routes are written down
AC-004-02
REQ-004-02
Given the five fixtures, when classified, then each returns its true type; given the event fixture submitted as a calendar, then the mismatch is detected
AC-004-03
REQ-004-03, 04, 08
Given a mock server with host A (past events only on its calendar, across 3 pages), host B (only on its profile) and a shared co-host C, when the sweeps run, then every event is stored once, all three hosts are linked, and discovered_via is correct
AC-004-04
REQ-004-06
Given a forced error on a calendar's last page, when the sweep ends, then past_events_complete is false and a retry is queued; given a clean retry, then it becomes true
AC-004-05
REQ-004-05
Given 257 existing hosts, when the command runs with its default dry run, then it lists targets and changes nothing; with --apply it creates them once, even if run twice
AC-004-06
REQ-004-09
Given an event that appears only as a partial list record, when the crawl finishes, then its detail page was fetched and the partial flag is clear
AC-004-07
REQ-004-10
Given a host excluded by command, when the next crawl runs, then their profile fields stay empty
AC-004-08
REQ-004-11
Given an event whose title changes between two fetches, when stored, then one new snapshot exists; given no change, then none
AC-004-09
REQ-004-12
Given 10,000 generated events, when the Events page and export run, then pages return quickly, and the export streams without loading all rows into memory
AC-004-10
REQ-004-13
Given a database with seeded problems, when the Data quality page loads, then each problem list shows the right count and its fix button runs the right command
Out of scope: guest lists and attendee data, categories, routing, Instagram.
Touches: crawler/parsers/ (classifier, calendar, profile), crawler/spiders/luma.py, lumacrawl/models.py and migrations, new commands enqueue_host_sweeps and exclude_host, views, templates, docs/luma_payloads.md, tests/fixtures/.
Open question for the owner: which two calendars and two profiles the agent should use for the live smoke fetches. If none are named, it picks from the existing database.
Spec 005: Categories, routing and drafts
Goal. After each crawl, every eligible event is matched to the right Instagram pages, and a ready-to-review draft (image, caption, alt text) exists for each match, with every decision explained.
Requirements
• REQ-005-01 Category and PageCategory models must exist, seeded from the category slugs found on Luma's discover page, with the launch set chosen by the owner.
• REQ-005-02 A pure, unit-tested scoring function must combine Luma's own categories and tags, keyword matches in title and description, and the host's usual category, with weights and thresholds stored as editable settings, and must return a score and a human-readable explanation.
• REQ-005-03 A route_events command, run after each crawl and on demand, must apply the eligibility check (future event, inside the page's lead-time window and geography, complete, not blocklisted, host not opted out, event not marked never-promote) and then the decision bands, and must record a RoutingDecision with outcome, score and reason for every event and page considered.
• REQ-005-04 An event must be routed to at most two pages by default (a setting), must never get two drafts for the same page, and a recurring-series setting must choose first occurrence only or every occurrence.
• REQ-005-05 RoutingRule must be built from a form (category is any of, text contains any of, city is in, text does not contain, send to page), with a Test button that lists the match count and the first 20 events without saving, and every change must be versioned through SettingsVersion with Revert.
• REQ-005-06 A Needs review page must list middle-band and uncategorised events, and let a user assign a category or page, or dismiss the event.
• REQ-005-07 Template per page must hold an image template (HTML and CSS) and a caption template, and a renderer must produce a 1080 by 1350 pixel JPEG under 8 MB from an event, including non-Latin text such as Devanagari without missing-glyph boxes.
• REQ-005-08 The caption renderer must fill the fields {title}, {date}, {time}, {city}, {venue}, {host}, keep captions within 2,200 characters, add the category's hashtags, always include a host credit and a pointer to the Luma page or link in bio, and add no Instagram handles in this spec.
• REQ-005-09 The host's cover image must never be used unless Host.cover_image_permission is granted, and the default templates must use an original graphic.
• REQ-005-10 A Post model with the fields in the platform plan must exist, and routing must create one in the Draft state per routed page and event, with alt text generated from the event facts.
• REQ-005-11 The pages Categories, Needs review, Routing rules, Templates (with a sample-event preview and version history) and Blocklists and opt-outs must exist.
• REQ-005-12 route_events --dry-run must print every decision and reason and write nothing.
Acceptance criteria
AC
Covers
Given, when, then
AC-005-01
REQ-005-02
Given a table of example events and expected scores, when scored, then results match exactly and each includes an explanation
AC-005-02
REQ-005-03, 12
Given events that are past, too far ahead, outside the geography, incomplete, blocklisted, opted-out and never-promote, when routed, then each is skipped with its own reason code; the dry run writes nothing
AC-005-03
REQ-005-04
Given an event matching three pages, when routed twice, then exactly two drafts exist and none is duplicated
AC-005-04
REQ-005-05
Given a rule, when Test is pressed, then the count and 20 samples show and no row is written; given a saved change, then Revert restores the earlier version
AC-005-05
REQ-005-07
Given an event titled in Hindi and English, when the image renders, then it is a 1080 by 1350 JPEG under 8 MB and a visual check shows no missing-glyph boxes
AC-005-06
REQ-005-08
Given a very long title and description, when the caption renders, then it is 2,200 characters or fewer, keeps the credit and link pointer, and contains no @ handle
AC-005-07
REQ-005-09
Given a host without permission, when a draft is made, then the cover image URL appears nowhere in the post
AC-005-08
REQ-005-10
Given a routed event, when the draft is created, then a Post in Draft state exists with image, caption and alt text
AC-005-09
REQ-005-02, 03
Given 50 events the owner has labelled by hand (tests/fixtures/routing_sample.csv), when routed, then auto-routed events are correct at or above the accuracy target the owner sets (suggested default 85%)
Out of scope: approval, scheduling, publishing, Instagram handles and tagging, and learning from rejections (spec 006).
Touches: new models and migrations, a routing module, the route_events command, an image renderer (a headless browser or an image library, agent's choice, used only for drawing the platform's own graphics), fonts, views, templates, tests/.
Open questions for the owner: the launch categories and the names of their Instagram pages; the accuracy target; the logo, colours and fonts for each page's template. Until the owner supplies them, the agent uses a neutral placeholder template.
Spec 006: Approval, scheduling and Practice publishing
Goal. The complete post lifecycle works end to end inside the system: drafts are reviewed and approved by the right people, scheduled into sensible slots, checked just before their time, and run through a publisher that only records what would have gone out. There is deliberately no code in this spec that can reach Instagram.
Requirements
• REQ-006-01 InstagramPage must be extended with the settings in the platform plan's data model, new pages must default to Practice, and a setting ALLOW_LIVE_MODE (default false) must block switching any page to Live until spec 008.
• REQ-006-02 The post states and transitions in the platform plan's approval table must live in one module with guards, invalid transitions must raise an error, and every transition must be audit-logged with the user and reason.
• REQ-006-03 Approval must be allowed only through can(), and a page's optional rules, a different person from the editor and two approvals, must be enforced.
• REQ-006-04 An edit to an approved post must return it to In review unless that page lets the editor approve.
• REQ-006-05 The Review queue must offer a one-by-one mode with keyboard keys (A approve, R reject, E edit) and swipe gestures on touch screens, bulk approve after a preview, filters, and a 10-minute undo for bulk actions.
• REQ-006-06 The Post page must show a phone-style preview, editors for caption, alt text, time and image template, the event as drafted against the event now, the state history, team comments, and approve and reject controls with a required reason on reject.
• REQ-006-07 Rejection reasons must be stored, and when five or more rejections on a page share a keyword or reason, the platform must suggest an exclusion rule, applied with one click and audit-logged.
• REQ-006-08 A scheduler must place approved posts in free slots inside each page's windows while respecting the daily cap and minimum gap, never after the event starts, re-plan when settings change, and honour a manual time chosen by a person, including by dragging on the Calendar.
• REQ-006-09 A pre-publish check one minute before each slot must confirm the event still exists, its title, date, venue and status match the approved version, the host has not opted out, and the image file is reachable. Any failure must move the post to Held with a plain reason. Token and Meta allowance checks are stubbed here and built in spec 008.
• REQ-006-10 When a re-crawl changes an event's title, date, venue or status, its unpublished posts must move to Held and the page's approvers must be notified.
• REQ-006-11 A publish_due_posts command, run every minute by the scheduler process, must run the pre-publish check on due approved posts and then write the full would-be payload to a PracticePublishLog and set the state practice_published. It must contain no Instagram client and make no network call.
• REQ-006-12 The same post must never be processed twice: running the publisher repeatedly must produce one log entry per post.
• REQ-006-13 Posts in Draft or In review whose event has started or whose lead-time window has closed must become Expired automatically.
• REQ-006-14 In-app and email notifications must be sent for drafts waiting (a daily digest) and, immediately, for Held and Failed posts.
• REQ-006-15 An emergency stop, global and per page, must halt scheduling and publishing at once, be available to Admin and Page Manager, and be audit-logged.
• REQ-006-16 The 53 legacy posts from spec 001 must be imported into Post as Draft with a legacy flag and must go through normal approval.
• REQ-006-17 The pages Pages, Page overview, Review queue, Post, Calendar, All posts, Schedule and limits, and Team must exist.
Acceptance criteria
AC
Covers
Given, when, then
AC-006-01
REQ-006-02
Given every state, when each possible transition is tried, then allowed ones succeed with an audit row and all others raise
AC-006-02
REQ-006-03, 04
Given a page requiring a different approver, when the editor tries to approve their own edit, then it is refused; given an approved post that is edited, then it returns to In review
AC-006-03
REQ-006-08
Given 10 approved posts, a cap of 2 a day, windows and a 3-hour gap, when scheduled, then no day exceeds 2, no two are within 3 hours, all fall in windows, and none is after its event starts
AC-006-04
REQ-006-09, 10
Given an approved post whose event title changes, when the pre-publish check or the next crawl runs, then the post is Held with a reason and the approvers are notified
AC-006-05
REQ-006-11
Given due approved posts, when publish_due_posts runs with network access blocked in the test, then it succeeds, logs the payloads, and no socket is opened
AC-006-06
REQ-006-12
Given the publisher run three times over the same due post, when finished, then one log entry exists
AC-006-07
REQ-006-01
Given a page in Practice, when a user tries to set it to Live, then it is refused because ALLOW_LIVE_MODE is false
AC-006-08
REQ-006-15
Given scheduled posts and the emergency stop pressed, when the next publisher run happens, then nothing is processed and the stop is in the audit log
AC-006-09
REQ-006-07
Given five rejections that contain the word "webinar", when the suggestion check runs, then an exclusion suggestion appears, and accepting it changes the rule and writes an audit row
AC-006-10
REQ-006-16
Given the legacy posts, when imported, then 53 Drafts exist, none approved, and the old publisher remains disabled
AC-006-11
REQ-006-13
Given a Draft whose event started an hour ago, when the expiry job runs, then it is Expired
Out of scope: the Meta API client, tokens, the real publish call, Live mode, host handles and tagging.
Touches: Post, PostComment, PracticePublishLog, Notification models and migrations, a state-machine module, a scheduling module, the publish_due_posts command wired into run_scheduler, views, templates, tests/.
Open questions for the owner: the list of rejection reasons (the platform plan's six are the default), and the time of the daily digest (default 09:00 IST).
Spec 007: Operations and hardening
Goal. The system runs on an always-on server, survives a crash, tells people in plain language when something is wrong, and is safe enough to hold Instagram credentials. Nothing in spec 008 starts until this spec is accepted.
Requirements
• REQ-007-01 The system must deploy to a Linux server from the repository with one documented procedure (Docker Compose, or systemd units, agent's choice) running the web app, the scheduler and the database, behind a TLS reverse proxy, with DEBUG off, ALLOWED_HOSTS set and secure cookies on. The same code must keep working under WSL.
• REQ-007-02 Production must use PostgreSQL. If the project currently uses SQLite, the data must be migrated with row counts verified table by table.
• REQ-007-03 Backups must run nightly, keep 14 daily and 8 weekly copies off the server, log success or failure, and have a documented, tested restore. Admin must see the backup list and download from the Backups page.
• REQ-007-04 Instagram tokens must be stored in an encrypted field with the key held in the environment, with a documented key-rotation procedure, and no secret may appear in any view, log line, exception message or export.
• REQ-007-05 A Health page must show the state of the web app, scheduler and crawler heartbeats, database size, last backup, queue delay, last successful run, disk space and app version, each with a traffic light and a plain explanation.
• REQ-007-06 Alerts must go by email, and optionally to a chat webhook, when a run fails or pauses, a backup fails, the scheduler heartbeat is missing for 5 minutes, disk use passes 85%, or a post fails.
• REQ-007-07 The Notifications and System settings pages must exist, covering alert channels, run-report recipients, retention periods and default caps and thresholds, with secrets always masked.
• REQ-007-08 Logs must be structured, rotated and free of personal data beyond what is needed, and the UI must show plain-language error pages instead of technical traces.
• REQ-007-09 A retention job must trim raw JSON on past events after a configurable period (default 180 days) while keeping typed columns and snapshots, and a purge_host command must remove a host and their events on request.
• REQ-007-10 A security review must be recorded in docs/security-review.md: manage.py check --deploy passing, a dependency audit with no unaddressed high findings, login throttling confirmed, CSRF and clickjacking protection confirmed, and upload size limits set.
• REQ-007-11 List pages and exports must stay responsive with 100,000 events and 300,000 event-host links on the target server.
• REQ-007-12 docs/runbook.md must explain in plain language how to restart services, restore a backup, rotate the encryption key, and what each alert means and does. docs/go-live.md must list the checks required before spec 008.
Acceptance criteria
AC
Covers
Given, when, then
AC-007-01
REQ-007-01
Given a fresh Linux server, when the documented procedure is followed, then the site is reachable over HTTPS and the scheduler is running
AC-007-02
REQ-007-02
Given the current database, when migrated to PostgreSQL, then row counts for every table match and the verify script passes on the new database
AC-007-03
REQ-007-03
Given a nightly backup, when restored to a scratch server, then the site starts and row counts match; a forced backup failure raises an alert
AC-007-04
REQ-007-04
Given a stored token, when the database is inspected directly, then the value is not readable; when an exception is raised during a token call, then the logs hold no token
AC-007-05
REQ-007-05, 06
Given the scheduler stopped for 6 minutes, when the Health page loads, then its light is red and an alert email was sent
AC-007-06
REQ-007-09
Given events older than the retention period, when the job runs, then raw JSON is cleared and typed columns remain; purge_host removes a host and their events
AC-007-07
REQ-007-10
Given the deployed settings, when manage.py check --deploy runs, then it reports no issues, and the dependency audit has no open high findings
AC-007-08
REQ-007-11
Given the load data set, when list pages and exports are timed, then list pages respond within 1 second at the 95th percentile and exports stream without exhausting memory
AC-007-09
REQ-007-12
Given a non-programmer following only the runbook, when asked to restart the scheduler and find the last backup, then both succeed unaided
Out of scope: Meta credentials and the real publish call (spec 008).
Touches: deployment files, settings split by environment, the encrypted field type, backup and retention commands, Health, Backups, Notifications and System settings pages, docs/.
Open questions for the owner: the hosting provider and region, the domain name, where off-server backups go, and which chat channel should receive alerts.
Spec 008: Instagram connection and live pilot
Goal. One Instagram page is connected through Meta's official API and publishes a small number of approved posts, reliably and exactly once each, with the owner's explicit go-ahead. The recommended route is the Instagram API with Instagram Login, using the permissions instagram_business_basic and instagram_business_content_publish. The agent must confirm current details in Meta's documentation before coding, because Meta changes them.
Requirements
• REQ-008-01 An Instagram client module must wrap creating a media container, polling its status, publishing, reading the account's content_publishing_limit, reading account details, and refreshing a token, with the Graph API version pinned in settings, timeouts on every call, and errors mapped to plain-language messages. Tests must use a mock Meta server and no live network.
• REQ-008-02 The Connection page must connect a page by Business Login for Instagram, or by pasting a token generated in the Meta app dashboard for team-owned accounts, store it encrypted, check that the account is Business or Creator (with plain guidance if not), and show username, account type and token expiry, with Reconnect and Disconnect.
• REQ-008-03 A daily job must refresh long-lived tokens older than 24 hours that expire within 14 days, managers must be warned 14 days before expiry, and a dead token must pause the page and raise an alert.
• REQ-008-04 The live publish path must run only when ALLOW_LIVE_MODE is true in the server environment and the page is set to Live. The UI must not be able to change that environment flag.
• REQ-008-05 Before creating a container the system must record a publishing attempt, and after publishing it must store the media ID and permalink. If a publish call times out, it must check the account's recent posts before any retry so one approval never yields two posts.
• REQ-008-06 Temporary errors must retry three times, after 5, 15 and 60 minutes. Permanent errors (expired token, rejected image, missing permission, cap reached) must move the post to Failed or reschedule it, with a plain message and the fix.
• REQ-008-07 The pre-publish check must now also confirm that the token is valid, that the account's remaining allowance read from Meta is above zero, and that the image URL answers from outside the server.
• REQ-008-08 Generated images must be served from a public HTTPS address with an unguessable file name, and kept until the post is published plus 7 days.
• REQ-008-09 The pilot page must run with a cap of one post a day and two approvals required, with no mentions, tags or stickers, and the caption and alt text sent exactly as approved.
• REQ-008-10 Pages that cannot use the API must have a manual publish flow: download the image and caption, then record the Instagram link, which sets the state published_manually.
• REQ-008-11 After each publish, the system must fetch the permalink to confirm the post exists, and raise an alert if it does not.
• REQ-008-12 The emergency stop must cover the live path.
• REQ-008-13 docs/meta-setup.md must give the owner step-by-step instructions for the Meta app, the Instagram product, the permissions and token generation, and must state whether app review is needed (it is for accounts the team does not own or manage).
Acceptance criteria
AC
Covers
Given, when, then
AC-008-01
REQ-008-01, 05
Given the mock Meta server, when a post is published, then the container is created, polled to ready, published, and the media ID and permalink are stored
AC-008-02
REQ-008-05
Given a mock server that times out after accepting the publish, when the retry logic runs, then it finds the post in recent media and creates no second post
AC-008-03
REQ-008-04
Given ALLOW_LIVE_MODE false and a page set to Live in the database, when the publisher runs, then no request is made to Meta
AC-008-04
REQ-008-03
Given an expired token on the mock, when the publisher runs, then the post becomes Failed with a Reconnect message, the page is paused and an alert is sent
AC-008-05
REQ-008-06, 07
Given a remaining allowance of zero, when a post is due, then it is rescheduled to the next window and not marked Failed
AC-008-06
REQ-008-09
Given the pilot page, when a post is approved once, then it does not publish until a second approval
AC-008-07
REQ-008-12
Given the emergency stop pressed, when a due approved post exists, then no call is made to Meta
AC-008-08
REQ-008-10
Given a manual-publish page, when the download is used and the link entered, then the post becomes published_manually with the link stored
AC-008-09
REQ-008-02
Given a personal account token, when connected, then the page shows plain guidance to switch to Business or Creator and no credential is saved
AC-008-10
all
Manual, by the owner: ten reviewed posts are published on the pilot page, each exactly once with no duplicates, a token refresh has been run, and the emergency stop has been tested live. Evidence goes in STATUS.md
The agent cannot do these and must ask the owner: create or own the Meta app, supply app credentials or tokens, name the pilot page, and give the written go-ahead to set ALLOW_LIVE_MODE.
Out of scope: host handles and tagging, bio-link pages, roundups, analytics, and any page beyond the pilot page (spec 009).
Touches: an instagram module, the Connection page, the token refresh job, the live branch of publish_due_posts, image hosting, settings, docs/meta-setup.md, tests/ with a mock Meta server.
Kickoff prompt and owner checklist
Export this document, the crawler spec and the platform plan as Markdown into docs/ in the repository, then paste the prompt below into the coding agent. The agent starts with the audit only and stops for the owner before spec 001.
You are working in the repository luma_crawler (Django + Scrapy), which already
contains real data and a working crawler. Read these files first, in full:
  docs/spec-driven-plan.md   (your operating rules and the eight specs)
  docs/crawler-spec.md       (crawler design and proxy rules)
  docs/platform-plan.md      (product plan, roles, UI plan)

Rules that never bend:
- Follow the operating rules and non-negotiables in spec-driven-plan.md.
- Do NOT publish to Instagram, add Instagram credentials, or run a full crawl.
- Back up the database before any change that could alter data.
- If code and a spec disagree, stop and write specs/<id>/DEVIATIONS.md.

Your first task is ONLY the Phase 0 audit:
1. Take the database backup and store it outside the repository.
2. Run the audit steps and write docs/baseline.md, comparing every figure in
   the owner's status note with what you actually find.
3. Create the specs/ folder structure and specs/000-constitution.md.
4. Create scripts/verify.sh (it may be minimal until spec 001).
5. Stop. Report: what you found, every difference from the status note, and
   the answers you need to the open questions in spec 001.

Do not start spec 001 until the owner replies. For every later spec: write
specs/<id>/spec.md from this document, write plan.md and wait for approval if
the spec changes models or touches publishing, write tests first, implement,
run scripts/verify.sh, and report using the format below.

Report format for each task:
  Task and requirement IDs:
  What changed (files):
  Commands run and their output (tests, check, migration check):
  Acceptance criteria now passing:
  Deviations or questions:
What the owner checks before accepting each spec
Spec
The owner personally checks
001
crontab -l shows no publisher; the 53 posts are still there but cannot publish; scripts/verify.sh passes; the exports match the numbers on screen
002
An invited test user sees only their page; Admin can see the audit log; a deactivated user is signed out
003
Starting, pausing and stopping a run from a phone browser; a typed URL submission is crawled; the schedule preview shows the right days in IST
004
One host's page shows past events from both routes and a complete sweep flag; the Data quality page shows real counts
005
Routing a real crawl creates drafts on the right pages for a hand-checked sample; the Hindi and English test image renders cleanly
006
A full cycle of draft, review, approval, schedule and a Practice log entry; the emergency stop halts it; nothing reached Instagram
007
The runbook alone is enough to restart a service and find the last backup; a backup restores to a scratch server
008
The owner supplies the Meta credentials, gives the written go-ahead, and watches the ten pilot posts go out once each
Rule for the owner: accept a spec only after seeing it work with your own eyes, not from the agent's report alone. If a check fails, the spec stays open.