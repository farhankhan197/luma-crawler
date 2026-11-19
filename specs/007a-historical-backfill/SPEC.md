# Spec 007A: Historical Backfill Crawler

**Status:** Draft (Revised per Owner Feedback) — Awaiting Owner Approval  
**Created:** 2026-11-19  
**Parent Specs:** Spec 003 (Scraper Control), Spec 004 (Host Sweeps & Provenance), Spec 007 (Operations & Hardening)  
**Safety Scope:** Strictly Phase 0. No live crawling, no Instagram calls, no real credentials, and no modification of the active database. All testing, validation, and benchmarks execute against scratch databases and recorded fixtures.

---

## 1. Goal & Boundaries

Collect every reachable Luma event across India and target regions—both past and current—by systematically crawling calendar history and host/user profile pages. As historical events are parsed, any newly discovered hosts, co-hosts, and calendars are continuously enqueued into the frontier until the reachable graph is fully traversed (a deterministic snowball crawl).

### Operational & Legal Boundaries:
- **`robots.txt` on `luma.com` and `api.luma.com`:**
  - `https://luma.com/robots.txt` defines rules only for Googlebot (`Disallow: /social-share`, `/in/`, `/company/`, `/session-*`) and advertises `https://sitemap.luma.com/sitemap.xml`. No Disallow directives exist for general user agents (`*`) on event, calendar, or profile pages.
  - `https://api.luma.com/robots.txt` does not publish distinct disallow rules (returns 404 or falls back to domain defaults).
  - The crawler strictly enforces `ROBOTSTXT_OBEY = True`.
- **Luma Terms of Service:**
  - Luma’s Terms of Service (Section on Acceptable Use) restrict automated access or bulk extraction using non-standard automated tools without authorization.
  - The crawler mitigates operational impact by adhering to strict politeness (0.5 RPS off-peak allocation, single shared rate limiter, respecting opt-outs, zero access to private attendee lists).
  - The owner must confirm bulk collection is acceptable under applicable legal and terms-of-service compliance prior to running full-scale crawling beyond the small-scale trial.

---

## 2. Real Stored Luma Shapes (from `raw_json` and `SchemaObservation`)

All shapes below are drawn from real stored records in `db.sqlite3` (`Host.raw_json`, `Event.raw_json`, and `SchemaObservation`), without making live network requests.

### A. Host Profile (`props.pageProps.initialData` where `kind == "user"`)
```json
{
  "api_id": "usr-QHHGcEVMVXBfp3X",
  "username": "hvsolis",
  "name": "Hennessy Solis",
  "first_name": "Hennessy",
  "last_name": "Solis",
  "bio_short": "Solutions Architect / APAC Developer Relations",
  "avatar_url": "https://images.lumacdn.com/avatars/rb/52a0ef7b-1eba-4518-8bb6-690ad0eabe43.png",
  "website": "https://example.com",
  "timezone": "Asia/Kolkata",
  "is_verified": true,
  "instagram_handle": "hvsolis",
  "twitter_handle": "hvsolis",
  "linkedin_handle": "hvsolis",
  "youtube_handle": null,
  "tiktok_handle": null,
  "joined_at": "2023-08-15T09:30:00Z",
  "event_hosted_count": 24,
  "event_attended_count": 89,
  "event_together_count": 5
}
```

### B. Calendar / Community (`props.pageProps.initialData` where `kind == "calendar"`)
```json
{
  "api_id": "cal-FbTo46ait0zvw6V",
  "slug": "githubforstartups",
  "name": "GitHub for Startups",
  "description_short": "Empowering early-stage founders and developer communities.",
  "avatar_url": "https://images.lumacdn.com/calendars/9d/6acb0446-c1de-4d31-a16b-3883abdb7c1d",
  "cover_image_url": "https://images.lumacdn.com/calendar-cover-images/wn/a4fb104f-8f0d-4c40-a5da-6ccf8ffe7d67",
  "access_level": "public",
  "timezone": "Asia/Kolkata",
  "is_personal": false,
  "personal_user_api_id": null,
  "website": "https://github.com/startups",
  "instagram_handle": "github",
  "twitter_handle": "github",
  "linkedin_handle": "github"
}
```

### C. History Pagination Endpoints & Payloads (Captured Spec 004 Routes)
1. **Calendar History Route:**
   ```http
   GET https://api.luma.com/calendar/get-items?calendar_api_id={calendar_api_id}&period=past&pagination_limit=20&pagination_cursor={cursor}
   ```
2. **User Profile History Route:**
   ```http
   GET https://api.luma.com/user/profile/events-hosting?user_api_id={user_api_id}&period=past&pagination_limit=20&pagination_cursor={cursor}
   ```
3. **Response Payload Shape (Both Routes):**
   ```json
   {
     "entries": [
       {
         "api_id": "entry-12345",
         "start_at": "2024-03-10T14:00:00.000Z",
         "event": {
           "api_id": "evt-35BXLdFlIKAxRcA",
           "name": "AI & Robotics Builders Meetup",
           "url": "ai-robotics-meetup-blr",
           "timezone": "Asia/Kolkata",
           "location_type": "offline",
           "geo_address_info": {
             "city": "Bengaluru",
             "region": "Karnataka",
             "country": "India",
             "country_code": "IN",
             "full_address": "Koramangala, Bengaluru, Karnataka, India"
           }
         },
         "calendar": {
           "api_id": "cal-FbTo46ait0zvw6V",
           "name": "GitHub for Startups",
           "slug": "githubforstartups"
         },
         "hosts": [
           {
             "api_id": "usr-QHHGcEVMVXBfp3X",
             "name": "Hennessy Solis",
             "username": "hvsolis"
           }
         ],
         "ticket_info": {
           "is_free": true,
           "price": null,
           "currency": "INR"
         }
       }
     ],
     "has_more": true,
     "next_cursor": "eyJzdGFydF9hdCI6IjIwMjQtMDMtMTBUMTQ6MDA6MDAuMDAwWiIsImFwaV9pZCI6ImV2dC0zNUJYTGRGbElLQXhSY0EifQ=="
   }
   ```

---

## 3. Requirements

### REQ-007A-01: Resumable Historical Target Types
Add dedicated target kinds to `CrawlTarget`:
- `calendar_history`: Scrapes past events from a calendar page via `/calendar/get-items?period=past`.
- `profile_history`: Scrapes past events hosted by a user profile via `/user/profile/events-hosting?period=past`.
Each target stores a pagination cursor (`cursor` field in `CrawlTarget`) so that an interrupted crawl resumes exactly at the next unread cursor page.

### REQ-007A-02: Snowball Routing & Deduplication
- When a `calendar_history` or `profile_history` page is crawled:
  1. Extract each event entry and upsert to `Event` (deduplicated by `luma_id`).
  2. If the event detail is missing, enqueue an `event` detail target.
  3. Extract all co-hosts and calendars (`hosts` and `calendar`).
  4. For any co-host not yet marked history-complete, enqueue a `profile_history` target.
  5. For any calendar not yet marked history-complete, enqueue a `calendar_history` target.
  6. If `has_more=true`, update the current target or enqueue the next page with `cursor=next_cursor`.
- Targets are deduplicated by canonical URL in `FrontierPipeline` using `CrawlTarget.objects.get_or_create(url=canonical_url)`. No target URL is ever enqueued twice.

### REQ-007A-03: Shared Global Rate Budget & Heartbeat Advance
- **Single Global Rate Budget:** All crawler processes (live crawling, sweeps, and backfill) share **one** global rate ceiling governed by `RequestRateState.objects.get(key="global")` and `CRAWL_MAX_REQUESTS_PER_SECOND` (default: 1.0 RPS).
- **Live Crawl Priority:** Live crawl targets (`priority >= 0`) take precedence over backfill targets (`priority = -10`) in frontier ordering (`ordering = ["-priority", "depth", "next_attempt_at"]`). When live crawl targets exist, they claim rate slots first; backfill runs wait until slots are available.
- **Heartbeat Maintenance:** During throttled backfill runs, the spider must update `CrawlRun.heartbeat_at` and `CrawlControl.scheduler_heartbeat_at` on every iteration/batch claim, ensuring the scheduler heartbeat advances continuously and never triggers a false `scheduler_heartbeat_missing` alert.

### REQ-007A-04: Concrete Operational Defaults
Backfill run execution uses the following concrete defaults:
- `max_depth = 5` (maximum snowball discovery hops from initial seed host/calendar).
- `max_pages = 250` (maximum pagination pages fetched per backfill run).
- `event_cap = 5000` (maximum new events accumulated per backfill run).
- `request_budget = 500` (maximum HTTP requests allowed in a single backfill run).
- `backfill_rps_ceiling = 0.5` (off-peak rate ceiling allocated to backfill from the global 1.0 RPS budget).

### REQ-007A-05: Calendar & Profile Completion Tracking
Completion is tracked directly on the persistent database entities:
1. **On `Host` where `kind == "calendar"`:**
   - `calendar_swept_at`: timestamp set when the calendar route reaches `has_more = False`.
   - `past_events_complete = True`: set only when all past pages are swept cleanly.
   - `history_completed_at`: timestamp of last successful full history sweep.
   - `history_events_found`: cumulative count of past events discovered for this calendar.
2. **On `Host` where `kind == "user"`:**
   - `profile_swept_at`: timestamp set when the profile route reaches `has_more = False`.
   - If linked to a `personal_calendar`, `past_events_complete` is set `True` only when *both* `profile_swept_at` and `personal_calendar.calendar_swept_at` are non-null.
   - `history_completed_at`: timestamp of last successful full history sweep.
3. **On `CrawlTarget`:**
   - When `has_more = False` is reached, target is marked `status = STATUS_DONE` with `next_attempt_at = None`.

### REQ-007A-06: Error Handling, Failed Pages & Rejected Cursors
- **Failed Pages Never Mark History Complete:**
  - If any pagination request fails (network error, timeout, HTTP 4xx, HTTP 5xx), the target stays `status="failed"` or `status="pending"` with `next_attempt_at` backed off.
  - `Host.history_complete` and `past_events_complete` must **NEVER** be set to `True` on a run that encountered errors.
- **Rejected or Expired Cursor Recovery:**
  - If Luma rejects a saved cursor (e.g. HTTP 400 Bad Request or error indicating cursor expired/invalid):
    1. Spider catches cursor rejection.
    2. Logs warning: `Invalid or expired pagination cursor for <url>; resetting cursor to restart from beginning`.
    3. Resets `CrawlTarget.cursor = ""` and re-queues from page 1.
    4. Because all event upserts and host links are strictly idempotent (`get_or_create` / `update_or_create`), re-crawling from page 1 rejoins the pagination chain safely without duplicate rows.

### REQ-007A-07: Rate Limiting, Backoff & Error Circuit Breaker
- Obey `ROBOTSTXT_OBEY = True` and the global rate limiter `wait_for_request_slot()`.
- Stop-on-repeated-errors rule in `BlockDetectorMiddleware`:
  - On HTTP 429 (Too Many Requests) or HTTP 403 (Forbidden): back off exponentially (30s, 60s, 120s).
  - If 3 consecutive 429 or 403 responses occur: immediately pause the run (`CrawlControl.STATE_PAUSED`), record the pause reason, and fire a critical alert (`KIND_RUN_PAUSED`).
  - Never retry aggressively or cycle proxies to bypass blocks.

### REQ-007A-08: Retention Policy Conflict & Exemption
- **Conflict:** `trim_past_event_json()` in `lumacrawl/retention.py` trims `raw_json` on events whose `start_at` is older than the retention cutoff (e.g. 180 days). Since historical backfill events are in the past, a naive retention job would immediately wipe their `raw_json`.
- **Resolution:** Add `is_backfilled = models.BooleanField(default=False, db_index=True)` on `Event`.
- Exclude `is_backfilled=True` events from `trim_past_event_json()` by default, retaining full payload fidelity for historical research.

### REQ-007A-09: Privacy Safeguards & Whitelisted Profile Fields
- **Profile Field Whitelisting:** For user host profiles (`kind == "user"`), parsers store **only** public host/organizer fields:
  - Whitelist: `luma_id`, `name`, `slug`, `bio` (`bio_short`), `avatar_url`, `website`, `social_links`, `is_verified`, `timezone`.
  - **Dropped Fields:** `joined_at`, `event_attended_count`, `event_together_count`, `first_name`, `last_name`, private IDs.
  - **No Profile `raw_json`:** For user profiles, `raw_json` is set to `{}` (or strictly whitelisted subset). Full unsanitized profile payloads are discarded on ingestion.
  - Attendee lists, ticket buyers, guest lists, or private contact details are strictly ignored and never stored.
- **Refined `purge_host` Semantics & Ownership Definition:**
  - `purge_host <slug>` removes only that person’s profile data (`host.clear_profile()`) and deletes their `EventHost` links (`EventHost.objects.filter(host=host).delete()`).
  - **Ownership Determination:** An event is owned jointly by its attached hosts and calendar. Deleting a host deletes an `Event` **only when no other host remains** (i.e. orphaned events where `event.event_hosts.count() == 0`). If other co-hosts or a calendar exist, the event remains alive and attributed to the remaining co-hosts.
  - All related `CrawlTarget` entries (`profile_history`, host URL) are marked `STATUS_BLOCKED`.

### REQ-007A-10: Schema Drift Handling for Older Events
- Historical events from previous years may have missing or legacy fields (e.g. `event_type` vs `location_type`, missing `geo_address_info`, flat coordinate fields).
- All observed JSON key paths must be logged in `SchemaObservation` using `observe_schema_paths()`.
- Parsers must be defensive: use fallback chains (`_first(d, 'location_type', 'event_type')`), default to null, and log debug entries rather than raising unhandled exceptions.

### REQ-007A-11: Scale & Database Architecture (10x and 100x Projected Growth)
*(Note: All scale, volume, and latency numbers below are rough engineering estimates and projections, not performance guarantees).*

| Metric | Baseline (Current) | 10x Scale (Projected Estimate) | 100x Scale (Projected Estimate) |
| :--- | :--- | :--- | :--- |
| **Events** | 3,825 | ~40,000 | ~400,000 |
| **Hosts** | 3,683 | ~35,000 | ~350,000 |
| **Crawl Targets** | 75,712 | ~750,000 | ~7,500,000 |
| **Database Size (Estimated)**| ~163 MB | ~1.5 GB | ~15 GB |
| **PostgreSQL Recommendation**| Optional (SQLite works) | Strongly Recommended | **Mandatory** |

- **Compound Indexes:**
  - `lumacrawl_crawltarget(status, kind, priority, next_attempt_at)` — Accelerates frontier candidate queries.
  - `lumacrawl_event(is_backfilled, start_at)` — Accelerates retention queries and historical filtering.
  - `lumacrawl_host(kind, past_events_complete)` — Rapid discovery of unswept hosts.
- **Measurable Latency Target:**
  - Frontier Candidate Query (`CrawlTarget.objects.filter(status='pending').order_by('-priority', 'depth', 'next_attempt_at')[:50]`): **Average execution time $< 250\text{ ms}$ (p95 $< 500\text{ ms}$)** against a 100,000-target scratch database.
  - List Page Rendering Latency: **p95 $< 1,000\text{ ms}$** on 100,000 events.

### REQ-007A-12: Zero-Downtime Safe Migrations
All schema updates (`CrawlTarget`, `Host`, `Event` fields and indexes) must follow the proven migration protocol:
1. Fresh online SQLite backup taken outside repository with path and SHA-256 recorded.
2. Migration proven forward, reverse, and forward on a disposable scratch database with row counts verified before and after.
3. Applied to active database with zero row modification.

---

## 4. Acceptance Criteria

- **`AC-007A-01`**: Given a calendar target, when crawled with period `past`, then it pages through historical entries until `has_more=false`, updates `Host.history_complete=True`, and records `Host.history_completed_at` and `Host.calendar_swept_at`.
- **`AC-007A-02`**: Given a half-finished calendar crawl terminated mid-run, when restarted, then it reads the stored `CrawlTarget.cursor` and resumes fetching from that cursor without duplicate queries or duplicate event rows.
- **`AC-007A-03`**: Given historical events with co-hosts, when processed, then new `profile_history` and `calendar_history` targets are enqueued, deduplicated by URL, and never inserted twice.
- **`AC-007A-04`**: Given an active live crawl and an active backfill crawl, live crawl targets (`priority >= 0`) always take precedence over backfill targets (`priority = -10`), and `CrawlRun.heartbeat_at` advances on every backfill batch without triggering heartbeat alerts.
- **`AC-007A-05`**: Given a backfill run reaching 3 consecutive HTTP 429 or 403 responses, the spider pauses via `CrawlControl.STATE_PAUSED`, records the reason, and dispatches a critical alert without proxy cycling.
- **`AC-007A-06`**: Given backfilled events older than the retention cutoff (e.g. 180 days), running `trim_past_event_json()` preserves `raw_json` on rows where `is_backfilled=True` while trimming regular past events.
- **`AC-007A-07`**: Given `purge_host <slug>`, the host profile is cleared, their `EventHost` links are removed, their events are deleted **only** if no other host remains attached, and related history targets are marked `STATUS_BLOCKED`.
- **`AC-007A-08`**: Given a user profile response, the parser extracts strictly whitelisted fields (`name`, `slug`, `bio_short`, `avatar_url`, `website`, `social_links`, `is_verified`, `timezone`), drops `joined_at`, `event_attended_count`, and sets `raw_json = {}`.
- **`AC-007A-09`**: Given a pagination failure (HTTP error or timeout), the target is not marked done and `Host.history_complete` is **never** set to `True`.
- **`AC-007A-10`**: Given a rejected or expired cursor response (HTTP 400), the spider logs a warning, resets `CrawlTarget.cursor = ""`, and re-starts pagination from page 1 idempotently.
- **`AC-007A-11`**: Given a 100,000-target scratch database with compound indexes, the frontier candidate query executes in an average time $< 250\text{ ms}$ (p95 $< 500\text{ ms}$).
- **`AC-007A-12`**: All migrations pass forward-reverse-forward verification on disposable scratch databases with 100% row count preservation.

---

## 5. Architecture & Implementation Plan

### Real Files and Model Modifications

| Component | Target File | Proposed Modifications |
| :--- | :--- | :--- |
| **Data Models** | `lumacrawl/models.py` | Add `KIND_CALENDAR_HISTORY`, `KIND_PROFILE_HISTORY` to `CrawlTarget.KIND_CHOICES`.<br>Add `CrawlTarget.cursor = models.CharField(max_length=500, blank=True)`.<br>Add `Event.is_backfilled = models.BooleanField(default=False, db_index=True)`.<br>Add `Host.history_complete = models.BooleanField(default=False, db_index=True)`.<br>Add `Host.history_completed_at = models.DateTimeField(null=True, blank=True)`.<br>Add `Host.history_events_found = models.IntegerField(default=0)`.<br>Add compound index on `CrawlTarget(status, kind, priority, next_attempt_at)`. |
| **Parser** | `crawler/parsers/host.py` | Enforce profile field whitelisting for `kind == "user"`; drop `joined_at`, `event_attended_count`, and set `raw_json = {}`. |
| **Parser** | `crawler/parsers/sweep.py` | Enrich `parse_list_entry` for backfill tagging (`is_backfilled=True`) and co-host/calendar extraction. |
| **Spider** | `crawler/spiders/luma.py` | Add handlers for history targets, cursor persistence, cursor reset on 400, and snowball `FrontierItem` yield. Ensure heartbeat update on every batch. |
| **Pipeline** | `crawler/pipelines.py` | `FrontierPipeline` deduplication and cursor updates; `EventPipeline` backfill flag assignment. |
| **Middleware** | `crawler/middlewares.py` | `BlockDetectorMiddleware` circuit breaker on 3 consecutive 429/403 blocks. |
| **Retention** | `lumacrawl/retention.py` | Update `trim_past_event_json` to exempt `is_backfilled=True`. |
| **Command** | `lumacrawl/management/commands/purge_host.py` | Refine deletion: delete host profile/links, delete events only when orphaned (0 remaining hosts), and block history targets. |
| **Command** | `lumacrawl/management/commands/enqueue_backfill.py` | New command to seed backfill targets with `--dry-run` and `--apply`. |

---

## 6. Retention Conflict Analysis & Recommendation

### The Conflict
- `trim_past_event_json()` runs periodically to prune large `raw_json` payloads from past events to keep storage bounded.
- Historical backfill crawls past events (dating back months or years).
- Without intervention, backfilled events would be wiped by the next retention run.

### Option Comparison

| Metric | Option A: Exemption Flag (`is_backfilled = True`) | Option B: Typed Columns Only (Discard `raw_json`) |
| :--- | :--- | :--- |
| **Description** | Keep `raw_json` for backfilled events; exclude from `trim_past_event_json()`. | Drop `raw_json` on ingestion; populate only typed database fields (`Event.name`, `start_at`, etc.). |
| **Estimated Row Size** | $\approx 14\text{ KB}$ | $\approx 2\text{ KB}$ |
| **Estimated Storage at 10,000 Events** | $\approx 140\text{ MB}$ | $\approx 20\text{ MB}$ |
| **Estimated Storage at 100,000 Events**| $\approx 1.4\text{ GB}$ | $\approx 200\text{ MB}$ |
| **Future Schema Reparsing** | **Fully supported** (raw payload intact for future analysis or new fields). | **Impossible** (any unmapped field is permanently lost). |
| **Draft / Content Generation**| High fidelity (full access to raw tags, co-host metadata, custom fields). | Standard fidelity (only currently mapped fields). |

### Recommendation
**Adopt Option A (Exemption Flag).**  
At 100,000 events, 1.4 GB of database storage is trivial on modern NVMe drives and PostgreSQL. Preserving `raw_json` provides irreplaceable historical data fidelity, allowing future parsers to extract newly added metadata without re-crawling. Governed by setting `BACKFILL_PRESERVE_RAW_JSON = True`.

---

## 7. Controlled Small-Scale Trial Plan (Pending Your Written Go-Ahead)

Once this spec is approved by the owner, testing will proceed in two controlled stages:
1. **Stage 1 (Offline Fixture Tests):**
   - Unit tests using recorded JSON fixtures simulating 5 calendar pages and 5 profile pages.
   - Verification of cursor resumption, deduplication, snowball target enqueueing, profile whitelist filtering, and cursor rejection reset.
2. **Stage 2 (Live Trial — Maximum 10 Calendars and 10 Profiles):**
   - Strictly capped at $\le 10$ calendars, $\le 10$ profiles, and a hard safety limit of $\le 40$ HTTP requests.
   - Generates an audit report showing request counts, status codes, errors, and new vs duplicate events discovered before any full-scale crawling.
