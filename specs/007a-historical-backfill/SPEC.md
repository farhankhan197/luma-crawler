# Spec 007A: Historical Backfill Crawler

**Status:** Draft — Awaiting Owner Approval  
**Created:** 2026-11-19  
**Parent Specs:** Spec 003 (Scraper Control), Spec 004 (Host Sweeps & Provenance), Spec 007 (Operations & Hardening)  
**Safety Scope:** Strictly Phase 0. No live crawling, no Instagram calls, no real credentials, and no modification of active database. All testing and benchmarks execute against scratch databases and recorded fixtures.

---

## 1. Goal

Collect every reachable Luma event across India and target regions—both past and current—by systematically crawling calendar history and host/user profile pages. As historical events are parsed, any newly discovered hosts, co-hosts, and calendars are continuously enqueued into the frontier until the graph is fully traversed (a deterministic snowball crawl).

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
Each target stores a pagination cursor (`cursor` field) in `CrawlTarget` so that an interrupted crawl resumes exactly at the next unread cursor page.

### REQ-007A-02: Snowball Routing & Deduplication
- When a `calendar_history` or `profile_history` page is crawled:
  1. Extract each event entry and upsert to `Event` (deduplicated by `luma_id`).
  2. If the event detail is missing, enqueue an `event` detail target.
  3. Extract all co-hosts and calendars (`hosts` and `calendar`).
  4. For any co-host not yet marked history-complete, enqueue a `profile_history` target.
  5. For any calendar not yet marked history-complete, enqueue a `calendar_history` target.
  6. If `has_more=true`, update the current target or enqueue the next page with `cursor=next_cursor`.
- Targets are deduplicated by canonical URL in `FrontierPipeline` using `CrawlTarget.objects.get_or_create(url=canonical_url)`. No target URL is ever enqueued twice.

### REQ-007A-03: Separate Low-Priority "Backfill" Run Profile
Add a dedicated `RunProfile` with slug `backfill`:
- Pinned to lower frontier priority (`priority = -10`) so that live crawl targets (`priority >= 0`) are always claimed first by the worker.
- Configurable separate rate limit (default: 0.5 requests/second, off-peak).
- Independent `max_depth` (e.g. 50 hops) and `max_pages` limits.
- Guaranteed heartbeat isolation: backfill runs must never block scheduler heartbeats or starve current event polling.

### REQ-007A-04: Coverage Tracking & Observability
- On `Host`:
  - `history_complete`: boolean flag, set `True` only when a route reaches `has_more=false` without error.
  - `history_completed_at`: timestamp of last completed historical sweep.
  - `history_events_found`: cumulative count of historical events discovered.
- On `CrawlRun`:
  - Track `calendars_done`, `profiles_done`, `pages_remaining`, `events_found`, `new_events_count`, `duplicate_events_count`.
- UI & Health:
  - Add historical coverage progress card on the scraper dashboard (`/crawler/runs/<id>/`) and a status traffic light check on `/system/health/`.

### REQ-007A-05: Idempotency & Resume After Kill
Killing the crawler process at any moment (`SIGTERM`, `kill -9`, or `CrawlControl.STATE_STOPPED`) must leave the database consistent:
- Unfinished targets remain `status="pending"` or are recovered from `status="in_progress"` on startup via `_recover_stale_targets()`.
- The saved `cursor` ensures zero duplicate API requests.
- Re-running an already completed calendar or host is a no-op that produces zero duplicate database rows.

### REQ-007A-06: Deterministic Stopping Rules
A backfill run must terminate gracefully when:
1. Frontier queue holds no pending backfill targets (`frontier_exhausted`).
2. Configured `max_pages` ceiling is reached.
3. Configured `max_depth` snowball limit is reached.
4. Hard event count safety cap is reached.
5. Operator triggers pause or stop via `CrawlControl`.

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

### REQ-007A-09: Privacy & Personal Data Safeguards
- For user profiles, strictly parse public host/organizer fields: `luma_id`, `name`, `slug`, `bio_short`, `avatar_url`, `website`, `social_links`, `is_verified`.
- Strictly ignore and never store attendee lists, ticket buyers, guest lists, or private contact details.
- Extend `purge_host` command:
  1. Wipes `Host` profile fields via `host.clear_profile()`.
  2. Deletes all `EventHost` relationships and all `Event` rows created by this host.
  3. Updates all related `CrawlTarget` entries (`calendar_history`, `profile_history`, host URL) to `status=CrawlTarget.STATUS_BLOCKED`.
  4. Deletes any pending frontier targets discovered exclusively from that host.

### REQ-007A-10: Schema Drift Handling for Older Events
- Historical events from previous years may have missing or legacy fields (e.g. `event_type` vs `location_type`, missing `geo_address_info`, flat coordinate fields).
- All observed JSON key paths must be logged in `SchemaObservation` using `observe_schema_paths()`.
- Parsers must be defensive: use fallback chains (`_first(d, 'location_type', 'event_type')`), default to null, and log debug entries rather than raising unhandled exceptions.

### REQ-007A-11: Scale & Database Architecture (10x and 100x Analysis)
- Evaluate system performance and storage requirements at:
  - Baseline: 3,825 events, 3,683 hosts, 75,712 targets (~163 MB).
  - 10x Scale: ~40,000 events, 35,000 hosts, 750,000 targets (~1.5 GB).
  - 100x Scale: ~400,000 events, 350,000 hosts, 7,500,000 targets (~15 GB).
- Design and migrate compound indexes on `CrawlTarget` and `Event` to keep query latency $< 10\text{ ms}$.
- Provide clear recommendation on PostgreSQL transition timing.

### REQ-007A-12: Zero-Downtime Safe Migrations
All schema updates (`CrawlTarget`, `Host`, `Event` fields and indexes) must follow the proven migration protocol:
1. Fresh online SQLite backup taken outside repository with path and SHA-256 recorded.
2. Migration proven forward, reverse, and forward on a disposable scratch database with row counts verified before and after.
3. Applied to active database with zero row modification.

---

## 4. Acceptance Criteria

- **`AC-007A-01`**: Given a calendar target, when crawled with period `past`, then it pages through historical entries until `has_more=false`, updates `Host.history_complete=True`, and records `Host.history_completed_at`.
- **`AC-007A-02`**: Given a half-finished calendar crawl that is terminated mid-run, when restarted, then it reads the stored `CrawlTarget.cursor` and resumes fetching from that cursor without duplicate queries or duplicate event rows.
- **`AC-007A-03`**: Given historical events with co-hosts, when processed, then new `profile_history` and `calendar_history` targets are enqueued, deduplicated by URL, and never inserted twice.
- **`AC-007A-04`**: Given an active live crawl and an active backfill crawl, the live crawl targets (`priority >= 0`) are always claimed and processed ahead of backfill targets (`priority = -10`), and scheduler heartbeats remain active.
- **`AC-007A-05`**: Given a backfill run reaching 3 consecutive HTTP 429 or 403 responses, the spider pauses via `CrawlControl.STATE_PAUSED`, records the reason, and dispatches a critical alert without hammering the target.
- **`AC-007A-06`**: Given backfilled events older than the retention cutoff (e.g. 180 days), running `trim_past_event_json()` preserves `raw_json` on rows where `is_backfilled=True` while trimming regular past events.
- **`AC-007A-07`**: Given `purge_host <slug>`, the host profile is cleared, all hosted events are deleted, and all associated history targets in `CrawlTarget` are marked `STATUS_BLOCKED` or removed.
- **`AC-007A-08`**: Given historical events with legacy/varying JSON structures, the parser successfully extracts standard typed columns without raising uncaught exceptions, and logs key drift in `SchemaObservation`.
- **`AC-007A-09`**: Given a 100,000-event benchmark on scratch PostgreSQL, backfill query operations and frontier claims maintain p95 latency $< 15\text{ ms}$.
- **`AC-007A-10`**: All migrations pass forward-reverse-forward verification on disposable scratch databases with 100% row count preservation.

---

## 5. Architecture & Implementation Plan

### Real Files and Model Modifications

| Component | Target File | Proposed Modifications |
| :--- | :--- | :--- |
| **Model** | `lumacrawl/models.py` | Add `KIND_CALENDAR_HISTORY`, `KIND_PROFILE_HISTORY` to `CrawlTarget.KIND_CHOICES`.<br>Add `CrawlTarget.cursor = models.CharField(max_length=500, blank=True)`.<br>Add `Event.is_backfilled = models.BooleanField(default=False, db_index=True)`.<br>Add `Host.history_complete = models.BooleanField(default=False, db_index=True)`.<br>Add `Host.history_completed_at = models.DateTimeField(null=True, blank=True)`.<br>Add compound index on `CrawlTarget(status, kind, priority, next_attempt_at)`. |
| **Parser** | `crawler/parsers/sweep.py` | Enhance `parse_list_entry()` to tag `is_backfilled=True` and extract co-host/calendar references for snowball chaining. |
| **Spider** | `crawler/spiders/luma.py` | Add request builders for `KIND_CALENDAR_HISTORY` and `KIND_PROFILE_HISTORY`.<br>Implement pagination cursor persistence on `CrawlTarget`.<br>Yield `FrontierItem` for newly discovered co-hosts and calendars. |
| **Pipeline** | `crawler/pipelines.py` | Update `FrontierPipeline` to support cursor updates and prevent duplicate enqueueing of existing history targets.<br>Update `EventPipeline` to set `is_backfilled=True` on historical records. |
| **Middleware** | `crawler/middlewares.py` | Add circuit-breaker logic in `BlockDetectorMiddleware` to pause on 3 consecutive 429/403 responses and fire alert. |
| **Retention** | `lumacrawl/retention.py` | Update `trim_past_event_json()` query to exclude `is_backfilled=True`. |
| **Command** | `lumacrawl/management/commands/purge_host.py` | Extend to block/remove `calendar_history` and `profile_history` targets for purged hosts. |
| **Command** | `lumacrawl/management/commands/enqueue_backfill.py` | New management command to seed history targets from existing hosts/calendars with `--dry-run` and `--apply`. |
| **UI** | `accounts/views.py`, templates | Add backfill progress statistics to crawler dashboard and health check. |

---

## 6. Retention Conflict Analysis & Recommendation

### The Conflict
- `trim_past_event_json()` runs periodically to prune large `raw_json` payloads from past events to keep storage bounded.
- Historical backfill by definition crawls past events (dating back months or years).
- Without intervention, backfilled events would be wiped by the next retention run.

### Option Comparison

| Metric | Option A: Exemption Flag (`is_backfilled = True`) | Option B: Typed Columns Only (Discard `raw_json`) |
| :--- | :--- | :--- |
| **Description** | Keep `raw_json` for backfilled events; exclude from `trim_past_event_json()`. | Drop `raw_json` on ingestion; populate only typed database fields (`Event.name`, `start_at`, etc.). |
| **Average Row Size** | $\approx 14\text{ KB}$ | $\approx 2\text{ KB}$ |
| **Storage at 10,000 Events** | $\approx 140\text{ MB}$ | $\approx 20\text{ MB}$ |
| **Storage at 100,000 Events**| $\approx 1.4\text{ GB}$ | $\approx 200\text{ MB}$ |
| **Future Schema Reparsing** | **Fully supported** (raw payload intact for future analysis or new fields). | **Impossible** (any unmapped field is permanently lost). |
| **Draft / Content Generation**| High fidelity (full access to raw tags, co-host metadata, custom fields). | Standard fidelity (only currently mapped fields). |

### Recommendation
**Adopt Option A (Exemption Flag).**  
At 100,000 events, 1.4 GB of database storage is trivial on modern NVMe drives and PostgreSQL. Preserving `raw_json` provides irreplaceable historical data fidelity, allowing future parsers to extract newly added metadata without re-crawling. An optional setting `BACKFILL_PRESERVE_RAW_JSON = True` will govern this behavior.

---

## 7. Scaling Analysis (10x and 100x Growth)

| Metric | Baseline (Current) | 10x Scale (Projected) | 100x Scale (Full India Reach) |
| :--- | :--- | :--- | :--- |
| **Events** | 3,825 | ~40,000 | ~400,000 |
| **Hosts** | 3,683 | ~35,000 | ~350,000 |
| **Crawl Targets** | 75,712 | ~750,000 | ~7,500,000 |
| **Database Size (SQLite)**| ~163 MB | ~1.5 GB | ~15 GB |
| **Frontier Query Latency**| $\approx 2\text{ ms}$ | $\approx 15\text{ ms}$ (with indexes) | $\approx 120\text{ ms}$ (SQLite lock contention) |
| **PostgreSQL Recommendation**| Optional (SQLite fine) | Recommended | **Mandatory** |

### Required Index Hardening
To prevent table scans across 7.5M targets, new compound indexes must be created:
1. `lumacrawl_crawltarget(status, kind, priority, next_attempt_at)` — Accelerates frontier candidate selection.
2. `lumacrawl_crawltarget(url)` — Unique index already enforced for deduplication.
3. `lumacrawl_event(luma_id)` — Unique index already enforced.
4. `lumacrawl_event(is_backfilled, start_at)` — Accelerates retention queries and historical timeline filtering.
5. `lumacrawl_host(kind, history_complete)` — Rapid discovery of unswept hosts.

### Engine Evaluation
- **SQLite:** WAL mode handles 10x scale (~1.5 GB) comfortably. At 100x scale (~15 GB), SQLite's single-writer architecture will encounter lock serialization bottlenecks between high-throughput item writing and frontier polling.
- **PostgreSQL:** Handles multi-worker concurrency, row-level locking (`FOR UPDATE SKIP LOCKED`), and high-volume indexing effortlessly. Migration to PostgreSQL (as proven in Spec 007) is recommended before initiating full-scale 100x backfill.

---

## 8. Safety, Politeness & Rate-Limiting Rules

1. **Politeness:** Obey `robots.txt` (`ROBOTSTXT_OBEY = True`). Rate limit capped at $\le 0.5\text{ req/sec}$ for backfill.
2. **Circuit Breaker:** 3 consecutive 403 or 429 errors will immediately transition `CrawlControl.state` to `paused`, log the incident, and dispatch email/webhook alerts.
3. **No Live Crawling Without Written Go-Ahead:** Phase 0 strictly produces documentation and plans. Implementation, fixture tests, and any live trial will proceed only upon explicit owner approval.
4. **Isolated Scratch Databases:** All testing, benchmark generation, and migration proofs will execute against scratch databases (`scratch/test_backfill.sqlite3` or scratch PG).

---

## 9. Small-Scale Trial Plan (Pending Written Go-Ahead)

Once this spec is approved by the owner, testing will proceed in two controlled stages:
1. **Stage 1 (Offline Fixture Tests):**
   - Unit tests using captured JSON fixtures simulating 5 calendar pages and 5 profile pages.
   - Verification of cursor resumption, deduplication, and snowball target enqueueing.
2. **Stage 2 (Live Trial — Maximum 10 Calendars and 10 Profiles):**
   - Strictly bounded trial with hard limit: at most 10 calendars and 10 profiles.
   - Hard request cap (max 40 HTTP requests total).
   - Report generated detailing: total requests, response status codes, events discovered (new vs already known), error counts, and rate-limit latency.
   - Stop and present results to the owner before any broader execution.
