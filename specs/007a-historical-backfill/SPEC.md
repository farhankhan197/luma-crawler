# Spec 007A: Historical Backfill Crawler

**Status:** Draft (Revised per Owner Feedback - Revision 3) — Awaiting Owner Approval  
**Created:** 2026-11-19  
**Parent Specs:** Spec 003 (Scraper Control), Spec 004 (Host Sweeps & Provenance), Spec 007 (Operations & Hardening)  
**Safety Scope:** Strictly Phase 0. No live crawling, no Instagram calls, no real credentials, and no modification of the active database. All testing, validation, and benchmarks execute against scratch databases and recorded fixtures.

---

## 1. Goal & Operating Framework

Collect every reachable Luma event across India and target regions—both past and current—by systematically crawling calendar history and host/user profile pages. As historical events are parsed, any newly discovered hosts, co-hosts, and calendars are continuously enqueued into the frontier until the reachable graph is fully traversed (a deterministic snowball crawl).

### Provenance of robots.txt & Terms of Service Status
1. **Robots.txt Source (Obtained Without Live Requests in Phase 0):**
   - In accordance with Phase 0 rules, **zero live network requests** were made.
   - The `robots.txt` directives for `luma.com` were retrieved directly from the repository's stored fixture at `tests/fixtures/live/robots.txt` (captured during Spec 004 on 2026-11-17):
     ```text
     User-agent: Googlebot
     Disallow: /social-share
     Disallow: /in/
     Disallow: /company/
     Disallow: /session-*

     Sitemap: https://sitemap.luma.com/sitemap.xml
     ```
     No Disallow directives exist for general user agents (`*`) on event, calendar, or user profile routes.
   - For `api.luma.com`: Audited during Spec 003/004 (`docs/crawler-spec.md`, lines 27 & 53) as a JSON API subdomain that does not serve a public `robots.txt` endpoint (returns 404).
   - Scrapy's `ROBOTSTXT_OBEY = True` is enforced globally across all spider runs.
2. **Luma Terms of Service Status (UNVERIFIED in Phase 0):**
   - **Status:** **UNVERIFIED in Phase 0.**
   - **URL:** `https://luma.com/terms`
   - **Retrieval Date:** Not retrieved during Phase 0 to ensure zero live outbound requests.
   - Per owner instruction, the full Terms of Service text will be personally reviewed and verified by the owner directly from `https://luma.com/terms` before granting written authorization for any live trial.

---

## 2. Real Stored Luma Shapes (from `raw_json` and `SchemaObservation`)

All shapes below are drawn from real stored records in `db.sqlite3` (`Host.raw_json`, `Event.raw_json`, and `SchemaObservation`), without live network calls.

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
  "instagram_handle": "github"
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
Each target stores a pagination cursor (`cursor = models.CharField(max_length=500, blank=True)`) in `CrawlTarget` so that an interrupted crawl resumes exactly at the next unread cursor page.

### REQ-007A-02: Snowball Routing & Deduplication
- When a `calendar_history` or `profile_history` page is crawled:
  1. Extract each event entry and upsert to `Event` (deduplicated by `luma_id`).
  2. If the event detail is missing, enqueue an `event` detail target.
  3. Extract all co-hosts and calendars (`hosts` and `calendar`).
  4. For any co-host whose `past_events_complete` is `False`, enqueue a `profile_history` target (unless depth limit is reached or host is tombstoned).
  5. For any calendar whose `past_events_complete` is `False`, enqueue a `calendar_history` target (unless depth limit is reached or host is tombstoned).
  6. If `has_more=true`, update the current target with `cursor=next_cursor`.
- Targets are deduplicated by canonical URL in `FrontierPipeline` using `CrawlTarget.objects.get_or_create(url=canonical_url)`. No target URL is ever enqueued twice.

### REQ-007A-03: Shared Global Rate Budget, Override Priority & Heartbeat Isolation
- **Global 1.0 RPS Hard Throttle Overrides Batch Share:**
  - All crawler processes (live crawls, sweeps, and backfill) share **one** global rate ceiling governed by `RequestRateState.objects.get(key="global")` and `CRAWL_MAX_REQUESTS_PER_SECOND` (default: 1.0 RPS total ceiling across the system).
  - The global 1.0 RPS limit is an **absolute hard throttle** that strictly overrides the batch-share rule at the HTTP network level.
  - The batch-share rule (20% backfill share / 80% live share) governs *frontier claim ordering* when pulling targets into memory.
  - When issuing network requests, every request must acquire a slot from the global rate limiter. If live requests are actively issuing at 1.0 RPS, backfill requests **cannot execute** and must wait.
  - Backfill is further subject to an off-peak ceiling of $\le 0.5\text{ RPS}$, meaning backfill can never consume more than 50% of system throughput even when no live crawl targets exist.
- **Definition of "Off-Peak":**
  - Off-peak hours are defined as 00:00:00 to 06:00:00 UTC (05:30 to 11:30 IST) daily, or whenever the pending live crawl queue has 0 unattempted targets.
  - During off-peak hours, backfill may consume up to `backfill_rps_ceiling = 0.5 RPS` (50% of the global 1.0 RPS limiter).
  - During peak hours (06:00:00 to 23:59:59 UTC), backfill is restricted to at most `0.2 RPS` (20% batch share), and live crawl targets always take strict precedence at the network level.
- **Heartbeat Isolation:**
  - The crawler spider process updates **strictly** `CrawlRun.heartbeat_at` on every batch iteration.
  - The spider **never** updates `CrawlControl.scheduler_heartbeat_at`.
  - The scheduler process updates `CrawlControl.scheduler_heartbeat_at` independently on its own timer.

### REQ-007A-04: Concrete Operational Defaults
Backfill run execution uses the following concrete defaults:
- `max_depth = 5` (maximum snowball discovery hops from initial seed host/calendar).
- `max_pages = 250` (maximum pagination pages fetched per backfill run).
- `event_cap = 5000` (maximum new events accumulated per backfill run).
- `request_budget = 500` (maximum HTTP requests allowed in a single backfill run).
- `backfill_rps_ceiling = 0.5` (off-peak rate ceiling allocated to backfill from the global 1.0 RPS budget).

### REQ-007A-05: Unified Canonical Completion Fields & `personal_calendar` Definition
All completion tracking uses the single canonical set of fields on `Host`:
1. **Canonical Completion Fields on `Host`:**
   - `Host.calendar_swept_at` (DateTimeField, nullable): Timestamp when the calendar past route reaches `has_more = False` cleanly.
   - `Host.profile_swept_at` (DateTimeField, nullable): Timestamp when the user profile past route reaches `has_more = False` cleanly.
   - `Host.past_events_complete` (BooleanField, default `False`, indexed): Set to `True` only when a host's history is 100% complete.
   *(Redundant fields `history_complete` and `history_completed_at` are eliminated).*
2. **Definition of `personal_calendar`:**
   - A user host on Luma (`Host.kind == "user"`) frequently owns a personal calendar (`cal-...`) where `personal_user_api_id == user.api_id` or `calendar.is_personal == True`.
   - `Host.personal_calendar` is a foreign key on the user host linking to the calendar's `Host` row (`ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL)`).
3. **Completion Logic:**
   - For a Calendar (`kind == "calendar"`): `past_events_complete = True` when `calendar_swept_at` is set.
   - For a User Host (`kind == "user"`):
     - If the user has a linked `personal_calendar`: `past_events_complete = True` if and only if **both** `profile_swept_at` is non-null AND `personal_calendar.calendar_swept_at` is non-null.
     - If the user has no personal calendar: `past_events_complete = True` when `profile_swept_at` is set.
4. **On `CrawlTarget`:**
   - When `has_more = False` is reached, the target is marked `status = STATUS_DONE` with `next_attempt_at = None`.

### REQ-007A-06: Failed Page Incompletion, Cursor Reset Limits & 400 Circuit Breaker
- **Failed Pages Never Mark History Complete:**
  - If any pagination request fails (network error, timeout, HTTP 4xx, HTTP 5xx), the target stays `status="failed"` or `status="pending"` with `next_attempt_at` backed off.
  - `Host.past_events_complete` must **never** be set to `True` on an errored run.
- **Limited Cursor Resets (Max 1 Per Target via Dedicated Field):**
  - If Luma rejects a saved cursor with HTTP 400 (Bad Request / expired cursor):
    1. Spider catches cursor rejection.
    2. Allows a maximum of **1 cursor reset** per target (tracked via dedicated `CrawlTarget.cursor_resets` integer field).
    3. On first 400 (when `target.cursor_resets == 0`): logs warning `Invalid or expired pagination cursor for <url>; resetting cursor to restart from beginning`, increments `CrawlTarget.cursor_resets = 1`, resets `CrawlTarget.cursor = ""`, and re-queues from page 1 once.
    4. On second 400 (when `target.cursor_resets >= 1`): target is marked `status = STATUS_FAILED` with `last_status_code = 400` and is **not** reset again.
- **Repeated 400s Count Toward Circuit Breaker:**
  - HTTP 400 responses on cursor pagination count toward the consecutive error threshold in `BlockDetectorMiddleware` (along with 429 and 403).
  - If 3 consecutive HTTP 400, 403, or 429 errors occur across targets, the spider immediately pauses the run (`CrawlControl.STATE_PAUSED`), logs the alert, and fires `KIND_RUN_PAUSED`.

### REQ-007A-07: Resuming Limits Across Runs & Truncation Reporting
- **Depth Limit Persistence:**
  - `depth` is stored on each `CrawlTarget` row. A target discovered from depth $d$ is saved with `depth = d + 1`. Stopping and restarting preserves the exact depth hierarchy.
  - When `target.depth >= max_depth` (default 5):
    - The spider finishes fetching events on target $A$, but suppresses enqueueing new co-hosts or calendars beyond `max_depth`.
    - Logs exact notice: `incomplete: depth limit hit for target <url> (depth=<depth> >= max_depth=<max_depth>); stopping snowball branch`.
    - `Host.past_events_complete` remains `False` for truncated branches where child snowballing was suppressed by depth limits.
- **Incomplete Depth Limit Report:**
  - Provide a reporting command `python manage.py backfill_report --incomplete-depth` (and summary section on `/crawler/runs/<id>/`) listing all hosts/calendars left incomplete due to depth truncation:
    - Columns: Host Slug, Kind (User/Calendar), API ID, Reached Depth, Events Found, Truncation Reason.
- **Event Cap Persistence:**
  - When `_new_events >= event_cap` (default 5,000 events) in the current run, the spider stops cleanly. Pending targets remain in `CrawlTarget(status="pending")` for the next scheduled run.

### REQ-007A-08: Retention Policy Conflict & Exemption
- **Conflict:** `trim_past_event_json()` in `lumacrawl/retention.py` trims `raw_json` on events whose `start_at` is older than the retention cutoff (e.g. 180 days). Since historical backfill events are in the past, a naive retention job would immediately wipe their `raw_json`.
- **Resolution:** Add `is_backfilled = models.BooleanField(default=False, db_index=True)` on `Event`.
- Exclude `is_backfilled=True` events from `trim_past_event_json()` by default, retaining full payload fidelity for historical research.

### REQ-007A-09: Privacy Safeguards, Profile Whitelisting, Tombstoning & Raw JSON Scrubbing
1. **Whitelisted Profile Fields & Social Handle Justifications:**
   - For user profiles (`Host.kind == "user"`), parsers store **only** justified public organizer fields:
     - `luma_id`, `name`, `slug`, `bio` (`bio_short`), `avatar_url`, `timezone`, `is_verified`.
     - `instagram_handle`: **Justified & Kept** — Required by Spec 005/006/008 to attribute and credit organizers on published Instagram posts (`@handle` attribution).
     - `website`: **Justified & Kept** — Required for operator verification of organizer authenticity and event legitimacy.
   - **Dropped Social Handles & Metadata:** `twitter_handle`, `linkedin_handle`, `youtube_handle`, and `tiktok_handle` are **dropped on ingestion** (unjustified for Instagram drafting; minimizes PII footprint).
   - `joined_at`, `event_attended_count`, `event_together_count`, `first_name`, `last_name`, and private IDs are dropped. For user profiles, `Host.raw_json` is set to `{}`.
   - Attendee lists, ticket buyers, guest lists, or private contact details are strictly ignored and never stored.
2. **Refined `purge_host` Semantics, Tombstone & Raw JSON Scrubbing:**
   - **Tombstone Semantics:** `purge_host <slug>` **retains strictly `Host.luma_id` and clears everything else**:
     - `Host.luma_id` is kept as a tombstone.
     - `Host.excluded = True` and `Host.opted_out = True` are set.
     - All other non-tombstone fields are cleared: `slug = ""`, `name = ""`, `bio = ""`, `avatar_url = ""`, `website = ""`, `social_links = {}`, `timezone = ""`, `is_verified = None`, `joined_at = None`, `event_hosted_count = None`, `event_attended_count = None`, `event_together_count = None`, `raw_json = {}`, `personal_calendar = None`, `calendar_swept_at = None`, `profile_swept_at = None`, `past_events_complete = False`, `cover_image_permission = "none"`, and `opt_out_reason = f"Purged by purge_host at {now}"`.
     - In `HostPipeline` and `FrontierPipeline`, pipelines strictly match tombstones by `luma_id` (`Host.objects.filter(luma_id=..., excluded=True).exists()`). If an incoming event references a tombstoned `luma_id`, profile fields are never re-populated and no new `CrawlTarget` is ever enqueued.
   - **Link Deletion:** Deletes `EventHost` links for that host (`EventHost.objects.filter(host=host).delete()`).
   - **Calendar-Attached & Co-Hosted Event Preservation:**
     - Events attached to a calendar (`event.calendar is not None` or `event.event_hosts.filter(host__kind='calendar').exists()`) are **KEPT**. They remain alive under their calendar community.
     - Co-hosted events with other remaining organizers are **KEPT**.
     - An event is deleted **ONLY IF** it was attached exclusively to that purged personal user and has NO calendar attached and NO other co-hosts attached (`event.calendar is None and event.event_hosts.count() == 0`).
   - **Event & EventSnapshot `raw_json` Scrubbing:** For every preserved event previously linked to the purged host:
     - The host’s `luma_id`, username, and name are completely scrubbed from `event.raw_json['hosts']` and `event.raw_json['user_api_id']`.
     - The host's `luma_id`, username, and name are also scrubbed from all associated `EventSnapshot.raw_json` copies (`EventSnapshot.objects.filter(event=event)`).
   - **Scrubbing & Non-Tombstone Field Verification Tests:**
     - A dedicated test asserts that every single non-tombstone field on `Host` is empty/null/false after purging.
     - A dedicated test inspects every preserved event and snapshot JSON payload (`json.dumps(event.raw_json)` and `json.dumps(snapshot.raw_json)`) and asserts that the purged host's `luma_id`, username, and name are completely absent (0 occurrences across all JSON strings).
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

### REQ-007A-12: Safe Migrations
All schema updates (`CrawlTarget`, `Host`, `Event` fields and indexes) must follow the proven safe migration protocol:
1. Fresh online SQLite backup taken outside repository with path and SHA-256 recorded.
2. Migration proven forward, reverse, and forward on a disposable scratch database with row counts verified before and after.
3. Applied to active database with zero row modification.

---

## 4. Acceptance Criteria

- **`AC-007A-01`**: Given a calendar target, when crawled with period `past`, then it pages through historical entries until `has_more=false`, updates `Host.calendar_swept_at`, sets `Host.past_events_complete=True`, and marks `CrawlTarget.status=STATUS_DONE`.
- **`AC-007A-02`**: Given a half-finished calendar crawl terminated mid-run, when restarted, then it reads the stored `CrawlTarget.cursor` and resumes fetching from that cursor without duplicate queries or duplicate event rows.
- **`AC-007A-03`**: Given historical events with co-hosts, when processed, then new `profile_history` and `calendar_history` targets are enqueued, deduplicated by URL, and never inserted twice.
- **`AC-007A-04`**: Given an active live crawl and an active backfill crawl, live crawl targets (`priority >= 0`) take precedence over backfill targets (`priority = -10`) while backfill receives a guaranteed minimum 20% batch share; the global 1.0 RPS limit overrides batch claims at the network level; the spider updates `CrawlRun.heartbeat_at` only, and the scheduler heartbeat advances independently without false alerts.
- **`AC-007A-05`**: Given a backfill run reaching 3 consecutive HTTP 429, 403, or repeated 400 responses, the spider pauses via `CrawlControl.STATE_PAUSED`, records the reason, and dispatches a critical alert without proxy cycling.
- **`AC-007A-06`**: Given backfilled events older than the retention cutoff (e.g. 180 days), running `trim_past_event_json()` preserves `raw_json` on rows where `is_backfilled=True` while trimming regular past events.
- **`AC-007A-07`**: Given `purge_host <slug>`, the host profile is tombstoned (keeps strictly `luma_id`, clears all other fields, sets `excluded=True`), their `EventHost` links are removed, their events are deleted **only** if no calendar and no other co-host remains attached, the host's `luma_id`, username, and name are completely scrubbed from remaining events' `raw_json`, and snowball crawling never re-adds the tombstoned host.
- **`AC-007A-08`**: Given a user profile response, the parser extracts strictly whitelisted fields (`name`, `slug`, `bio_short`, `avatar_url`, `website`, `instagram_handle`, `is_verified`, `timezone`), drops `twitter_handle`, `linkedin_handle`, `youtube_handle`, `tiktok_handle`, `joined_at`, `event_attended_count`, and sets `raw_json = {}`.
- **`AC-007A-09`**: Given a pagination failure (HTTP error or timeout), the target is not marked done and `Host.past_events_complete` is **never** set to `True`.
- **`AC-007A-10`**: Given a rejected or expired cursor response (HTTP 400), the spider resets `CrawlTarget.cursor = ""` and restarts pagination from page 1 at most once; a second 400 marks the target failed and counts toward the 3-error circuit breaker.
- **`AC-007A-11`**: Given a crawl reaching `max_depth`, the spider logs `"incomplete: depth limit hit for target <url>"`, suppresses child snowball enqueues, leaves `past_events_complete=False` on truncated branches, and records the host in the incomplete depth report.
- **`AC-007A-12`**: Given a 100,000-target scratch database with compound indexes, the frontier candidate query executes in an average time $< 250\text{ ms}$ (p95 $< 500\text{ ms}$). All migrations pass forward-reverse-forward verification on disposable scratch databases with 100% row count preservation.

---

## 5. Architecture & Implementation Plan

### Real Files and Model Modifications

| Component | Target File | Proposed Modifications |
| :--- | :--- | :--- |
| **Data Models** | `lumacrawl/models.py` | Add `KIND_CALENDAR_HISTORY`, `KIND_PROFILE_HISTORY` to `CrawlTarget.KIND_CHOICES`.<br>Add `CrawlTarget.cursor = models.CharField(max_length=500, blank=True)`.<br>Add `Event.is_backfilled = models.BooleanField(default=False, db_index=True)`.<br>Confirm & index canonical completion fields on `Host`: `calendar_swept_at` (DateTimeField), `profile_swept_at` (DateTimeField), `past_events_complete` (BooleanField), and `personal_calendar = ForeignKey('self', null=True, blank=True, on_delete=SET_NULL)`.<br>Add compound index `models.Index(fields=["status", "kind", "priority", "next_attempt_at"])` on `CrawlTarget`.<br>Add compound index `models.Index(fields=["kind", "past_events_complete"])` on `Host`. |
| **Parser** | `crawler/parsers/host.py` | Enforce profile whitelisting for `kind == "user"` (keep `instagram_handle` and `website`; drop other social handles, `joined_at`, `event_attended_count`, and set `raw_json = {}`). |
| **Parser** | `crawler/parsers/sweep.py` | Enrich `parse_list_entry` for backfill tagging (`is_backfilled=True`) and co-host/calendar extraction. |
| **Spider** | `crawler/spiders/luma.py` | Handlers for history targets, cursor persistence, max 1 cursor reset on 400, depth truncation logging, and snowball `FrontierItem` yield. Update `CrawlRun.heartbeat_at` only. Enforce minimum 20% backfill batch share subject to global 1.0 RPS limiter override. |
| **Pipeline** | `crawler/pipelines.py` | `FrontierPipeline` deduplication, tombstone checks, and cursor updates; `EventPipeline` backfill flag assignment. |
| **Middleware** | `crawler/middlewares.py` | `BlockDetectorMiddleware` circuit breaker on 3 consecutive 429/403/repeated-400 errors. |
| **Retention** | `lumacrawl/retention.py` | Update `trim_past_event_json` to exempt `is_backfilled=True`. |
| **Command** | `lumacrawl/management/commands/purge_host.py` | Refine deletion: tombstone host (keep strictly `luma_id`, clear all other fields), delete `EventHost` links, preserve calendar-attached and co-hosted events, scrub host from preserved events' `raw_json`, and block history targets. |
| **Command** | `lumacrawl/management/commands/enqueue_backfill.py` | New command to seed backfill targets with `--dry-run` and `--apply`. |
| **Command** | `lumacrawl/management/commands/backfill_report.py` | New reporting command to list hosts left incomplete by depth limit. |

### Migration Plan (Safe Migrations)
1. **Migration on `lumacrawl`:**
   - Add `cursor` to `CrawlTarget`.
   - Add `is_backfilled` to `Event`.
   - Add compound indexes:
     - `lumacrawl_crawltarget(status, kind, priority, next_attempt_at)`
     - `lumacrawl_event(is_backfilled, start_at)`
     - `lumacrawl_host(kind, past_events_complete)`
   - Verify `Host.personal_calendar`, `Host.calendar_swept_at`, and `Host.profile_swept_at` schema definition.
2. **Verification Protocol:**
   - Full SQLite backup to `C:\Users\farha\Documents\LumaCrawlerBackups\` outside git.
   - Forward, reverse, and forward cycle on `scratch/proof.sqlite3` with row counts verified before and after.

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
   - Verification of cursor resumption, deduplication, snowball target enqueueing, profile whitelist filtering, cursor reset limits, tombstone blocking, and raw JSON scrubbing verification test.
2. **Stage 2 (Live Trial — Maximum 10 Calendars and 10 Profiles):**
   - Strictly capped at $\le 10$ calendars, $\le 10$ profiles, and a hard safety limit of $\le 40$ HTTP requests.
   - Generates an audit report showing request counts, status codes, errors, and new vs duplicate events discovered before any full-scale crawling.
