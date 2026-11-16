# Luma Event Crawler: Coding Agent Spec

Nov 5, 2026

## Goal and scope

Build a Django app with an embedded Scrapy crawler that discovers every public Luma event by walking a graph: seed pages lead to events, events lead to hosts, and hosts lead to their other events and co-hosts, until no unseen host or event remains. Everything lands in Postgres through Django models, and the crawler can be stopped and resumed at any point.

**In scope**

- Public event, calendar, host-profile, city and category pages on luma.com (lu.ma links redirect and must be normalised)
- Every field Luma shows to a logged-out visitor: title, times, timezone, venue and coordinates, ticket and price info, hosts, tags and categories, cover image, visibility, capacity or sold-out flags
- Recursive host and co-host discovery, with change tracking on re-crawl

**Out of scope**

- Guest lists, RSVPs, attendee names, chats, or anything behind a login
- Private or unlisted events
- Registering, buying tickets, or any write action on Luma

**Honest caveat for the agent:** "every event on Luma" is a target, not a guarantee. Luma has no public sitemap or keyword search (search returns HTTP 401), so coverage depends on how well the seed list and the host graph reach. Track coverage as a metric rather than assuming it.

## Ground rules

The crawler must be polite, stoppable, and limited to public data. The agent treats these as requirements, not suggestions.

- **robots.txt and Terms:** fetch `https://luma.com/robots.txt` at start, honour it with `ROBOTSTXT_OBEY = True`, and log any Disallow rule that affects a planned URL pattern. Link Luma's Terms of Service in the README and flag that the owner must confirm bulk collection is acceptable before a full run. The research for this spec could not read robots.txt, so this check is unfinished.
- **Rate limits:** `AUTOTHROTTLE_ENABLED = True`, start delay 1.5 s, `CONCURRENT_REQUESTS_PER_DOMAIN = 2`, target concurrency 2.0, and a hard global ceiling configurable in settings. Honour `429` and `Retry-After`.
- **Blocks are a stop signal:** on repeated `403`, `429`, or a challenge page, the spider backs off exponentially, then pauses the whole crawl and logs why. It must not escalate with CAPTCHA solving, fingerprint spoofing, or headless-browser tricks.
- **Identification:** send a truthful `User-Agent` with a contact address from an env var, for example `LumaResearchCrawler/1.0 (+mailto:...)`.
- **People data:** hosts are often private individuals. Store only fields Luma publishes on the public profile or event page. Provide a management command `exclude_host <slug>` that deletes a host's profile fields and blocks re-collection, and a `purge_host` variant that removes their events too.

## Stack and architecture

Scrapy does the fetching and scheduling, Django owns storage and the crawl frontier, and BeautifulSoup is used only to pull the `__NEXT_DATA__` script tag out of server-rendered HTML. The real data is JSON, so the parser works on dicts, not CSS selectors.

| Component | Choice | Role |
| --- | --- | --- |
| Language / runtime | Python 3.12 | Everything |
| Web / ORM | Django 5.x | Models, admin, management commands, REST read API (optional) |
| Crawler | Scrapy 2.11+ | Spider, middlewares, pipelines, AutoThrottle |
| HTML parsing | BeautifulSoup4 + lxml | Extract `<script id="__NEXT_DATA__">` JSON |
| Database | PostgreSQL 15+ (SQLite allowed for dev) | `JSONField` for raw payloads |
| Integration | `scrapy` runs inside Django via `django.setup()` in the Scrapy settings module | Pipelines write with the ORM |
| Concurrency note | ORM calls in pipelines wrapped with `sync_to_async` or run in `deferToThread` | Avoids `SynchronousOnlyOperation` under Twisted |
| Config | `django-environ` and a `.env` file | Contact email, proxy file path, limits |
| Tests | pytest, pytest-django, saved HTML and JSON fixtures | No live network in tests |

Data flow in one line: **frontier row in DB → Scrapy request → proxy and throttle middlewares → response → parser → item → pipeline upserts Event, Host, links → new hosts and events are written back to the frontier.**

## Luma data sources

Luma is a Next.js app. Public pages embed a full JSON snapshot in `<script id="__NEXT_DATA__">`, and the site's own client calls a public JSON API at `api.luma.com` for lazy-loaded lists. Prefer the JSON over visible HTML in every case, because it survives redesigns and gives exact values.

| Source | URL pattern | What it yields | Notes |
| --- | --- | --- | --- |
| Discover landing | `luma.com/discover` | Cities and categories with slugs, `api_id`, event counts | Seed list; read `props.pageProps.initialData` |
| City page | `luma.com/<place-slug>` | Upcoming events embedded in `__NEXT_DATA__` | e.g. `sf`, `nyc`, `london` |
| Category page | `luma.com/<category-slug>` | Category info only; events lazy-load | Use the paginated API instead |
| Paginated discover API | `api.luma.com/discover/get-paginated-events` | Event list, `has_more`, `next_cursor` | Cursor pagination; legacy `api.lu.ma` host does not serve these paths |
| Calendar page | `luma.com/<calendar-slug>` or `luma.com/calendar/cal-...` | Calendar metadata and its events, past events with the right period parameter | Includes the calendar's owner id and each event's creator id |
| Event page | `luma.com/<event-slug>` | Full event record, hosts, ticket types, location | Primary detail source |
| Host profile | `luma.com/user/<name>` | Public profile and hosted events | The recursion edge from host to events |

**Not available:** keyword search (`api.luma.com/search/get-results` returns 401), a public sitemap of events, guest lists.

**Step zero for the agent, before any model is final:** the exact API parameter names, response keys and the way an event, calendar and city page differ in `__NEXT_DATA__` were not captured during research. Event, calendar and city pages all share the `luma.com/<slug>` shape, so the parser must classify a page from the shape of its JSON, not its URL. The agent should fetch one real sample of each page type, save it under `tests/fixtures/`, write a short `docs/luma_payloads.md` listing the real field paths, and only then lock the schema in the next section. Where a field is missing in the fixtures, store the whole payload in `raw_json` rather than guessing.

## Data model

Eight Django models (the six below plus `CrawlRun` and `SchemaObservation`) in an app called `lumacrawl`. Treat the field list as a starting point and adjust it to the real payload paths found in step zero. Every model with Luma data keeps a `raw_json` column so no data point is lost when the typed columns miss something.

| Model | Key fields | Constraints and notes |
| --- | --- | --- |
| `Host` | `luma_id` (usr- or cal- id), `kind` (user or calendar), `slug`, `name`, `bio`, `avatar_url`, `website`, social links as JSON, `raw_json`, `excluded` (bool), `first_seen_at`, `last_crawled_at` | `luma_id` unique. A host can be a person or an organisation calendar; keep both in one table with `kind` |
| `Event` | `luma_id` (evt- id), `slug`, `url`, `name`, `description`, `start_at`, `end_at`, `timezone`, `cover_url`, `visibility`, `location_type`, `venue_name`, `address`, `city`, `region`, `country`, `lat`, `lng`, `is_free`, `price_min`, `price_max`, `currency`, `ticket_types` JSON, `capacity`, `is_sold_out`, `requires_approval`, `categories` JSON, `tags` JSON, `calendar` FK to Host (null), `raw_json`, `content_hash`, `first_seen_at`, `last_seen_at` | `luma_id` unique; indexes on `start_at`, `city`, `calendar`. Store datetimes in UTC plus the original timezone name |
| `EventHost` | `event` FK, `host` FK, `role` (creator, host, co-host, calendar owner) | Unique together on event and host. This table is the recursion graph |
| `EventSnapshot` | `event` FK, `content_hash`, `raw_json`, `captured_at` | Written only when `content_hash` changes, so edits and cancellations are tracked |
| `CrawlTarget` | `url` (canonical), `kind` (seed, city, category, calendar, event, host), `luma_id`, `status` (pending, in_progress, done, failed, blocked), `priority`, `depth`, `discovered_from` FK to self, `attempts`, `last_status_code`, `next_attempt_at`, `last_crawled_at`, `recrawl_after` | `url` unique. This is the persistent frontier and the dedupe set |
| `Proxy` | `host`, `port`, `protocol`, `country`, `anonymity`, `success_count`, `fail_count`, `score`, `cooldown_until`, `last_used_at`, `active` | Unique on host, port and protocol. Loaded from the CSV, see the proxy section |

Also add a small `CrawlRun` table (`started_at`, `finished_at`, `stats` JSON) for per-run counters: pages fetched, events new or changed, hosts discovered, blocks hit.

`SchemaObservation` (`path`, `page_kind`, `count`, `first_seen_at`, `last_seen_at`) records which JSON field paths Luma's payloads contain, and feeds the schema-drift check in the next section.

**Additions for host sweeps and the UI:** `Host` gains `profile_swept_at`, `calendar_swept_at` and `past_events_complete`. `Event` gains `discovered_via`. `CrawlTarget.kind` replaces `host` with `host_profile` and `host_calendar`, and gains `source` (`seed`, `discovered`, `manual`). New tables: `UrlSubmission` (see Manual URL submission) and a one-row `CrawlControl` (see UI plan).

**Canonicalisation rule:** lower-case the host, rewrite `lu.ma` to `luma.com`, strip query strings and trailing slashes, and store the result in `CrawlTarget.url`. Without this the same page is crawled twice under two domains.

## Recursive crawl algorithm

The frontier lives in the `CrawlTarget` table, not in Scrapy's in-memory queue, so a crash or a restart loses nothing. The crawl is finished when no pending target remains, which is the fixed point of the host graph.

1. **Seed.** `manage.py seed_frontier` fetches `luma.com/discover`, reads every city and category slug, and inserts them as `CrawlTarget` rows at depth 0 and top priority. An optional `--seeds file.txt` adds known calendar or host URLs.
2. **Feed the spider.** The spider connects to the `spider_idle` signal. Each time it goes idle, it claims a batch (for example 100) of rows with `status = pending` and `next_attempt_at <= now`, ordered by priority then depth, marks them `in_progress`, and yields requests. If the batch is empty and nothing is in flight, the spider is allowed to close.
3. **Classify the page** from its `__NEXT_DATA__` shape, then route it:
    - **City or discover page:** upsert the events listed, and enqueue each event URL.
    - **Category page:** call the paginated discover API with the cursor until `has_more` is false, one chained request per page.
    - **Event page:** parse the full record, upsert `Event`, create `Host` and `EventHost` rows, and enqueue every host or calendar not yet in the frontier.
    - **Host or calendar page:** upsert the profile, page through all its hosted events (upcoming and past), enqueue unseen events, and enqueue co-hosts seen on them. This is the recursion edge the project exists for.
4. **Deduplicate** at insert with `bulk_create(ignore_conflicts=True)` on the unique canonical URL, so concurrent workers cannot create duplicates.
5. **Mark outcome.** `200` sets `done` and `last_crawled_at`. `404` sets `done` and flags the event as removed. Network errors and `5xx` retry up to 3 times with exponential backoff through `next_attempt_at`, then `failed`. Block signals set `blocked` and trigger the pause rule in Ground rules.
6. **Recover on start.** Rows stuck in `in_progress` for over 15 minutes return to `pending`.
7. **Re-crawl.** Future events are re-fetched on a schedule (default every 24 hours), past events once, hosts weekly, using `recrawl_after`. Write an `EventSnapshot` only when `content_hash` changes.

**Controls** on the `crawl_luma` command: `--max-depth`, `--max-pages`, `--city <slug>`, `--only events|hosts`, `--dry-run`.

**Saturation metric:** log new hosts and new events per 100 pages fetched. When both approach zero, the graph reachable from the seeds is exhausted. Events not linked to any seed or reachable host are, by design, invisible, and the run report should say so.

## Extracting events from hosts

Every `Host` row the crawler has stored must get a full sweep of the events that host runs, past and upcoming. Luma exposes two routes to a host's past events, and the crawler uses both because each can hold events the other does not. This section replaces the single "host or calendar page" bullet in the crawl algorithm.

| Route | Applies to | URL | What it returns |
| --- | --- | --- | --- |
| Calendar | Hosts of kind `calendar`, and a user's personal calendar when one exists | `luma.com/<calendar-slug>` or `luma.com/calendar/cal-...` | The calendar's events, upcoming and past, plus the calendar's owner id and each event's creator id |
| User profile | Hosts of kind `user` | `luma.com/user/<name>` | The events that person hosts |

**Rules**

1. **Split the host target.** `CrawlTarget.kind` gains two values, `host_profile` and `host_calendar`, in place of the single `host`. A new `Host` creates the target for the route that matches its kind.
2. **Try both for people.** A user host can also own a personal calendar (the calendar payload carries a `personal_user_api_id`). When a profile sweep or an event payload reveals such a calendar, enqueue its `host_calendar` target too. Events found by both routes are merged on `luma_id`.
3. **Sweep to exhaustion.** Page through each route until it reports no more results, collecting past and upcoming events. Use the cursor or period parameters the real responses show, as captured in step zero.
4. **Enqueue what is new.** For every event not in the database, create an `event` target. For every co-host or calendar on those events not yet stored, create a `Host` and its sweep target. This is how the graph keeps growing.
5. **Record provenance.** Store which route found each event in `Event.discovered_via` (`calendar`, `profile`, `discover`, `manual`) and keep a row in `EventHost` for every host the event lists.
6. **Track completeness per host.** Add `Host.profile_swept_at`, `Host.calendar_swept_at` and `Host.past_events_complete` (bool). The flag turns true only when a route returned its last page without error. A host with the flag false is retried before any re-crawl.
7. **Detail pages fill the gaps.** List responses may carry only part of an event. Queue the event page for any event whose record is partial, so every data point is captured.

**Open point for step zero:** the research found that both routes exist and that calendars can return past events, but it did not capture the exact parameter names or response keys for past-event paging on either route. The agent must record them from real responses before building the sweeps, and must not assume that the two routes return identical fields.

## Self-learning behaviour

"Self-learning" here means the crawler adjusts its own priorities, schedules and parsing from what it observes, using plain counters and rules. No machine-learning model is needed, and the agent should not add one.

| Behaviour | Signal it learns from | What changes |
| --- | --- | --- |
| Host yield scoring | New events found per host page, tracked as an exponential moving average on `Host` | High-yield hosts get higher `priority`; hosts yielding nothing new decay and drop to the back |
| Adaptive re-crawl | Whether a host or event changed since the last fetch | Interval halves after a change and doubles after each unchanged crawl, within a floor of 6 hours and a cap of 30 days |
| Seed expansion | New city or category slugs seen inside event or discover payloads | Inserted automatically as `CrawlTarget` seeds, so coverage grows without manual lists |
| Schema drift watch | Field paths present in each `__NEXT_DATA__` payload, counted in a `SchemaObservation` table (path, count, first seen) | New paths are logged for review. If an expected path vanishes from over 20% of recent pages, the crawl pauses and reports a parser-health failure |
| Parser fallback chain | Whether the primary extractor returns a valid event | Falls back in order: embedded `__NEXT_DATA__`, then the API JSON, then BeautifulSoup over the page's Open Graph meta tags and any `application/ld+json` block. The record is flagged `partial` when a fallback was used |
| Throttle and proxy tuning | Latency, status codes, per-proxy success rate | AutoThrottle adjusts delay; proxy scores adjust selection (next section) |

Each behaviour must be a small, separately testable function with its thresholds in settings, so the owner can tune them without code changes.

## Proxy rotation from Free_Proxy_List.csv

The attached file has 100 rows with these columns: `ip, anonymityLevel, asn, country, isp, latency, org, port, protocols, speed, upTime, upTimeSuccessCount, upTimeTryCount, updated_at, responseTime`. The sample rows are a mix of `elite` and `transparent` proxies using `http`, `https`, `socks4` and `socks5`, last updated on 2026-11-04. Free proxies are slow, short-lived and often hosted in data centres, so the design treats them as an optional extra, never a dependency.

| Decision | Rule | Reason |
| --- | --- | --- |
| Default path | Direct connection is the default; proxies are enabled by `USE_PROXIES=true` | Free proxies fail often, and the crawl must still work without them |
| Anonymity filter | Keep `elite` and `anonymous`; drop `transparent` | Transparent proxies pass the client IP along, so they add risk and no benefit |
| Protocol filter | Keep `http` and `https` for the first version; skip `socks4` and `socks5` | Scrapy's built-in proxy middleware does not speak SOCKS. Add a SOCKS bridge later only if needed |
| Initial score | `upTimeSuccessCount / upTimeTryCount` from the CSV | Seeds the ranking before any real traffic |
| Freshness | Re-validate at start with a health check against one neutral HTTPS URL set in env; drop any proxy that fails twice | The list is a day old and free proxies churn within hours |
| Security | Never send logins, cookies or API keys through a free proxy; keep TLS certificate verification on | A free proxy can read or alter unencrypted traffic |

**Components**

- `manage.py load_proxies <path>` reads the CSV, validates the columns, applies the filters above, and upserts `Proxy` rows.
- `ProxyMiddleware` (a downloader middleware ordered before Scrapy's `HttpProxyMiddleware`) picks a proxy by weighted random choice on `score`, skips any in cooldown, and sets `request.meta['proxy']`.
- On the response path: success raises the score (moving average); timeout, connection error or `407` lowers it and starts a cooldown; five consecutive failures set `active = False`.
- If every proxy is out of cooldown, fall back to the direct connection instead of waiting.

**Two limits that must hold regardless of proxy count**

- The request-rate limits from Ground rules are global. Adding proxies must not raise the overall requests per second, and the delay is not tracked per proxy.
- A `403`, `429` or challenge page from Luma is a block signal for the whole crawl, not a proxy failure. It triggers the pause rule and does not trigger a retry through a different proxy. Using proxies to rotate around a block is out of scope for this project.

## Django integration

The Scrapy project lives inside the Django repository and boots Django itself, so pipelines can use the ORM directly.

- **Bootstrap:** the Scrapy `settings.py` sets `DJANGO_SETTINGS_MODULE` and calls `django.setup()` before anything imports a model.
- **Writes from Twisted:** pipelines run inside Scrapy's event loop, and Django's ORM is synchronous. Wrap every database call with `deferToThread` or `sync_to_async`, and use `transaction.atomic()` per item so an event, its hosts and its links commit together.
- **Upserts:** `update_or_create` keyed on `luma_id`. Compute `content_hash` from the normalised payload, and write an `EventSnapshot` only when it differs.
- **Running it:** `crawl_luma` builds a `CrawlerProcess(get_project_settings())`. The Twisted reactor cannot restart in one process, so a scheduled re-crawl must launch a fresh process, for example from cron or `subprocess`.
- **Admin:** register every model with list filters (event date, city, host kind, target status) and search on name and slug. Make `CrawlTarget` and `Proxy` read-mostly.

| Command | Purpose |
| --- | --- |
| `seed_frontier` | Load discover cities and categories, and optional seed file, into `CrawlTarget` |
| `load_proxies <csv>` | Import, filter and score the proxy list |
| `check_proxies` | Health-check active proxies and update scores |
| `crawl_luma` | Run the spider with the controls from the crawl section |
| `crawl_stats` | Print counts by status, new events and hosts per run, saturation trend, proxy health |
| `export_events` | Dump events to CSV or JSONL with filters |
| `exclude_host <slug>` | Remove a host's profile data and block re-collection |

**Environment variables** (read with `django-environ`): `DATABASE_URL`, `CRAWLER_CONTACT_EMAIL`, `USE_PROXIES`, `PROXY_CSV_PATH`, `PROXY_HEALTHCHECK_URL`, `CRAWL_MAX_CONCURRENCY`, `CRAWL_START_DELAY`, `RECRAWL_FUTURE_HOURS`, `HOST_YIELD_DECAY`.

Ship a `docker-compose.yml` with Postgres and the app, and a `.env.example` with every variable above.

## Manual URL submission

The crawl will miss pages, so the UI has an input for adding URLs by hand. The person must state the type of each URL, because several Luma page kinds share the `luma.com/<slug>` shape and the scraper cannot tell them apart from the address alone.

**Declared types**

| Type in the form | Routed to | Then the crawler does |
| --- | --- | --- |
| Event | `event` target | Parse the event, upsert hosts, enqueue unseen hosts |
| Calendar | `host_calendar` target | Full calendar sweep, past and upcoming, then enqueue each new event |
| User profile | `host_profile` target | Full profile sweep, then enqueue each new event |
| City | `city` target | Read the city's events, enqueue each |
| Category | `category` target | Page the discover API for the category, enqueue each event |

**Behaviour**

1. **Two ways in:** a single-URL form (type dropdown plus URL field), and a bulk box that takes one `type,url` pair per line or a CSV upload.
2. **Validate on submit:** the domain must be `luma.com` or `lu.ma`, the URL is canonicalised with the same rule as the frontier, and a URL already in `CrawlTarget` with status `done` is reported as a duplicate, with a "re-crawl anyway" option.
3. **Priority:** manual targets are inserted with `source = manual` and top priority, so the spider takes them next.
4. **Type check after the first fetch:** the parser classifies the page from its JSON. If the result disagrees with the declared type, the submission is set to `type_mismatch`, nothing is written, and the UI shows the detected type with a one-click resubmit.
5. **Feedback:** each submission has a visible status (`queued`, `crawling`, `done`, `failed`, `type_mismatch`), the counts of events and hosts it produced, and the error text on failure.

**Model:** `UrlSubmission` with `url`, `declared_type`, `detected_type`, `status`, `target` (FK to `CrawlTarget`), `events_found`, `hosts_found`, `error`, `submitted_by`, `created_at`. `CrawlTarget` also gains `source` (`seed`, `discovered`, `manual`).

## UI plan

A staff-only web UI inside the same Django project, built with Django templates and HTMX. No separate single-page app. It lets the owner submit missed URLs, watch the crawl, and browse and export the data. Access uses Django login with `is_staff`, CSRF on every form, and no public pages, because the UI shows host profile data and controls a crawler.

| Page | Path | Purpose | Key elements |
| --- | --- | --- | --- |
| Dashboard | `/` | Crawl health at a glance | Totals for events, hosts and queue by status; new hosts and events per 100 pages; crawl state (running, paused, blocked) with the last block reason; Pause and Resume buttons |
| Submit URLs | `/submit/` | Add missed pages | Single form and bulk box (see wireframe); table of recent submissions with status |
| Queue | `/queue/` | Inspect the frontier | `CrawlTarget` list filtered by status, kind and source; Retry, Cancel, Bump priority |
| Events | `/events/` | Browse and export | Filters for date range, city, host, free or paid, and `discovered_via`; text search; CSV and JSONL export of the filtered set |
| Event detail | `/events/<id>/` | Every captured field | All typed fields, hosts with roles, change history from `EventSnapshot`, raw JSON viewer |
| Hosts | `/hosts/` | Browse hosts | Filters for kind and sweep completeness; sort by yield score and event count |
| Host detail | `/hosts/<id>/` | One host and their events | Profile fields; Past and Upcoming event tabs; sweep status for the profile and calendar routes with a Re-sweep button for each; Exclude host with a confirmation step |
| Runs | `/runs/` | History and alerts | `CrawlRun` stats, parser-health failures, schema-drift notices |
| Proxies | `/proxies/` | Manage the proxy pool | Score, status and cooldown per proxy; CSV upload; the `USE_PROXIES` switch |

**Submit URLs wireframe**

```text
Submit URLs
+--------------------------------------------------------------+
| Type   [ Event v ]    URL  [ https://luma.com/...          ]   |
|        (Event / Calendar / User profile / City / Category)     |
|                                         [ Add to queue ]        |
+--------------------------------------------------------------+
| Bulk: one "type,url" per line, or upload CSV                    |
| [ calendar,https://luma.com/genai-sf                      ]    |
| [ user,https://luma.com/user/example                      ]    |
|                                  [ Choose CSV ]  [ Add all ]    |
+--------------------------------------------------------------+
| Recent submissions                                              |
| URL                    Type      Status         Events  Hosts   |
| luma.com/genai-sf      Calendar  done           212     14      |
| luma.com/abc123        Event     type_mismatch  -       -       |
|                        detected: Calendar   [ Resubmit as it ]  |
+--------------------------------------------------------------+
```

**Crawl control:** the UI never runs Scrapy inside a web request. Add a one-row `CrawlControl` table (`state`: running, paused or stopped; `pause_reason`; `updated_at`). The Pause and Resume buttons write to it, and the spider reads it on every idle cycle. A Start button launches `crawl_luma` as a separate background process.

**Behaviour rules**

- Server-side pagination everywhere, since the tables can reach hundreds of thousands of rows, with indexes on every filtered column.
- Live updates by HTMX polling every 5 seconds on the Dashboard, Queue and Submit pages only. No websockets in version one.
- Exports stream from the database rather than building the file in memory.
- The Exclude host action requires a typed confirmation, because it deletes profile data.
- Show a notice on the Dashboard when `USE_PROXIES` is on, since free proxies lower reliability.

## Layout and build order

```text
luma_crawler/
  manage.py
  scrapy.cfg
  docker-compose.yml
  .env.example
  config/                  # Django project (settings, urls)
  lumacrawl/               # Django app
    models.py  admin.py
    management/commands/   # seed_frontier, load_proxies, check_proxies,
                           # crawl_luma, crawl_stats, export_events, exclude_host
  crawler/                 # Scrapy project
    settings.py            # calls django.setup()
    spiders/luma.py
    parsers/               # next_data.py, event.py, host.py, calendar.py, discover.py
    middlewares.py         # ProxyMiddleware, block detector
    pipelines.py           # EventPipeline, HostPipeline
    learning.py            # yield scoring, adaptive recrawl, schema watch
    urls.py                # canonicalisation, page-type classification
  tests/
    fixtures/              # saved HTML and JSON per page type
  docs/luma_payloads.md    # real field paths found in step zero
```

Build in this order. Each milestone ends with a check the agent runs before moving on.

1. **Payload discovery.** Fetch one real page of each type, save fixtures, write `docs/luma_payloads.md`. *Done when* every field in the data model is mapped to a real path or marked absent.
2. **Scaffold.** Django project, app, models, migrations, docker-compose, settings and env handling. *Done when* `manage.py check` and `migrate` pass on Postgres.
3. **Parsers.** Pure functions from fixture to dict, with the BeautifulSoup `__NEXT_DATA__` extractor. *Done when* parser tests pass with no network.
4. **Pipelines and upserts.** Items to models, hashing, snapshots, host links. *Done when* feeding a fixture twice creates no duplicates and one snapshot at most.
5. **Frontier and spider.** Seeding, `spider_idle` feeding, routing by page type, retry and recovery. *Done when* a small `--max-pages 20` run against live Luma, at the polite settings, fills the tables.
6. **Recursion.** Host and co-host expansion with depth and page limits. *Done when* a run seeded with a single calendar reaches that host's other calendars and events.
7. **Learning behaviours.** Yield scoring, adaptive recrawl, schema watch, fallback chain.
8. **Proxies.** CSV loader, middleware, scoring, health check, and the global-limit rule. Tested with a local mock proxy.
9. **Operations.** `crawl_stats`, `export_events`, `exclude_host`, admin, README with the compliance notes.

**Added milestones.** Insert *Host sweeps* after milestone 6: both routes (calendar and user profile) page to exhaustion for every stored host, with `past_events_complete` set correctly; done when a mock host with 3 pages of past events yields all of them from each route and a merged, duplicate-free set. Insert *Manual submissions* after milestone 8: `UrlSubmission`, type validation and the `type_mismatch` flow. Insert *UI* before Operations: pages in the order Submit URLs, Dashboard, Queue, Events, Hosts, Runs, Proxies, then `CrawlControl`; done when a URL submitted in the UI is crawled and its status updates on the page without a reload.

## Testing and acceptance criteria

The project is done when every row below passes. Tests use saved fixtures and a local mock server, never live Luma, except the one small smoke run in milestone 5.

| Check | How | Pass criteria |
| --- | --- | --- |
| Parser accuracy | pytest over fixtures of each page type | Every mapped field matches a hand-checked expected value; missing fields come back as null, not errors |
| Idempotency | Run the pipeline on the same fixtures twice | Row counts unchanged, no new `EventSnapshot` |
| URL canonicalisation | Unit tests with `lu.ma`, `luma.com`, trailing slash, query strings | All variants map to one `CrawlTarget` |
| Recursion | Mock server with a small graph of hosts and events, including a cycle and a shared co-host | Every node visited exactly once; crawl terminates |
| Crash recovery | Kill the process mid-run, restart | `in_progress` rows return to `pending`; final data equals an uninterrupted run |
| Politeness | Mock server logging request times | Global rate never exceeds the configured ceiling, with or without proxies enabled |
| Block handling | Mock server returning `429` and a challenge page | Crawl pauses, logs the reason, and does not rotate proxies to retry |
| Proxy logic | Local mock proxies, some failing | Failing proxies cool down and deactivate; direct fallback works; `transparent` and SOCKS rows are filtered out |
| Schema drift | Fixture with a key removed from over 20% of pages | Parser-health failure raised and crawl paused |
| Exclusion | Run `exclude_host` on a test host | Profile fields cleared, host never re-collected on the next crawl |
| Coverage report | `crawl_stats` after a seeded run | Shows counts by status, new hosts and events per 100 pages, and the saturation trend |

**Added checks**

- **Host sweep:** a mock host with past events reachable only through its calendar and others only through its profile ends with all of them stored, no duplicates, and `past_events_complete = true`. A forced error on the last page leaves the flag false and the host retried.
- **Manual submission:** each of the five declared types is routed to the right target kind. A URL declared as Event that is actually a calendar ends as `type_mismatch` with no rows written. A duplicate URL is reported, not silently re-queued.
- **Bulk input:** a pasted block with one malformed line imports the valid lines and reports the bad one by line number.
- **UI access:** every page redirects to login for anonymous users, and every form rejects a missing CSRF token.
- **Crawl control:** setting `CrawlControl` to paused stops the spider from claiming new targets within one idle cycle, and Resume restarts it.

**Open questions for the owner before a full run**

- Has the use of Luma's data at this scale been cleared against Luma's Terms of Service, and is there an official API or data-sharing route that would be better than crawling?
- Which cities or categories matter first, so the initial seed list can be narrowed instead of starting with the whole site?
- What is the data used for? That decides how long host profile data is kept and how deletion requests are handled.
