# Spec 007A: Historical Backfill Crawler — Deviations & Open Items

All deviations, architectural refinements, and open items recorded per owner review instructions.

---

## 1. Stage 2 Live Crawl Trial (VERIFIED / TRIAL COMPLETE — Full Backfill Pending Owner Review)
- **Requirement:** `Stage 2 Live Trial` (10 calendars, 10 profiles, max 40 requests, no snowballing, backup verification).
- **Status:** **TRIAL COMPLETE / VERIFIED**.
- **Execution Evidence:** Approved live trial executed on 2026-11-19. Online backup of `db.sqlite3` created and verified (SHA-256: `a3b6c938a1f9d713198f0d797dc2da695cbadc27bf1cee4548341e8dff176a0e`, 173.8 MB). Run executed against cloned copy `scratch/stage2_trial.sqlite3`.
- **Results:** 28 requests completed with 100% HTTP 200 OK across 20 approved targets (average latency 471.6 ms; peak RPS ~0.14). 2,460 events processed: 1,023 new events harvested and 1,437 duplicates deduplicated. 0 HTTP 429/403/400 errors, 0 challenge pages, 0 parse failures. 4 unexpected payload fields identified and cataloged. Full report recorded in `docs/stage2-trial-report.json` and Section 9 of `STATUS.md`.
- **Next Stage:** Large-scale crawling remains paused awaiting owner review of trial report.

## 2. Dedicated `cursor_resets` Tracking Field
- **Design Refinement:** Added dedicated field `cursor_resets = models.IntegerField(default=0)` on `CrawlTarget` instead of conflating resets with general network attempt counters (`attempts`).
- **Behavior:** Allows at most 1 cursor reset per target on HTTP 400. Repeated 400s mark the target `STATUS_FAILED` and count toward the 3-error circuit breaker.

## 3. Off-Peak Definition
- **Window:** Defined as 00:00:00 to 06:00:00 UTC (05:30 to 11:30 IST), or when the pending live crawl queue is empty (0 items).
- **Ceiling:** Off-peak backfill rate ceiling is 0.5 RPS; peak backfill rate ceiling is 0.2 RPS. Live crawls always possess network-level priority under the global 1.0 RPS limiter.

## 4. Peak Rate Allocation & Throttling (0.2 RPS Ceiling)
- **Deviation/Refinement:** Historical backfill runs are throttled to a hard maximum ceiling of 0.2 RPS (1 request every 5 seconds) during peak hours (06:00:00 to 23:59:59 UTC).
- **Rationale & Guardrail:** The system operates under a single global rate limiter governed by `RequestRateState(key="global")` with a 1.0 RPS ceiling across all processes. During peak hours, backfill is limited to a 20% batch share and 0.2 RPS ceiling even if the live crawl queue has idle moments, ensuring that live current-event discovery is never starved and Luma API load is minimized. Backfill can only expand up to 0.5 RPS during off-peak hours (00:00 to 06:00 UTC).

## 5. Snowball Country/Region Filter & Challenge Guard Scoping
- **Snowball Filter:** Implemented optional `snowball_country` and `snowball_region` filters on `LumaSpider` (`--snowball-country`, `--snowball-region` CLI flags) so that relation enqueuing (co-hosts and community calendars) is restricted to events located within the defined geographic scope (e.g. `IN`), preventing international relation drift from global community calendars.
- **Challenge Guard Scoping:** Binary challenge pattern matching (e.g. `b"captcha"`) must be scoped to non-JSON/HTML responses or root challenge error payloads. In Stage 3, a legitimate HTTP 200 OK JSON response containing an organizer with `"youtube_handle": "captcha32"` tripped the substring detector. Scoping to non-JSON responses eliminates false positive stops on valid organizer profile data while preserving protection against real HTML challenge pages.

## 6. Automatic Crash Recovery for Stale Active Run Locks
- **Context:** When a crawling process is killed abruptly at the OS level (`SIGKILL` or Windows `taskkill /F`), Django's `finally:` cleanup block in `crawl_luma.py` cannot execute.
- **Initial Behavior:** The database retained `CrawlRun` records with `active_slot=1`, causing immediate subsequent runs to fail with `CommandError: A crawl is already active.`
- **Automatic Recovery Refinement:** Updated `lumacrawl/run_control.py` (`process_is_alive`) and `lumacrawl/management/commands/crawl_luma.py` (`_get_or_create_run`) so that a plain restart automatically inspects whether the active run's PID belongs to a live OS process (using Win32 `GetExitCodeProcess` on Windows to avoid false positives from stale process handles). If the process is dead, `crawl_luma` automatically transitions the stale run to `STATUS_STOPPED`, clears `active_slot=None`, resets all `in_progress` targets to `STATUS_PENDING` (preserving saved cursors), and resets `CrawlControl.state = 'running'`. No operator intervention or manual SQL queries are required. Tested and verified in `tests/test_spec007a_automatic_recovery.py`.

## 7. Calendar-First Queue Priority and Request Budget Allocation
- **Observation:** In Stage 4, calendar history targets were prioritized ahead of profile history targets. With 172 incomplete depth-0 calendars seeded, the 150-request budget was completely consumed by depth-0 calendar sweeps (0 profiles and 0 depth-2 targets crawled).
- **Stage 5 Resolution:** In Stage 5, seed calendars were capped at 10 to force the frontier to advance past seed calendars. This successfully drove execution of 11 profile history targets, 124 depth-1 targets, and 12 depth-2 snowball targets within the 150-request budget.

## 8. API URL Canonicalization Query Parameter Preservation
- **Issue:** `crawler/urls.py` `canonicalise()` previously stripped all query parameters (`urlunparse((scheme, host, path, '', '', ''))`). While appropriate for human-facing web URLs (`luma.com/event-slug?k=v` -> `luma.com/event-slug`), this collapsed all API sweep URLs (`https://api.luma.com/calendar/get-items?calendar_api_id=...&period=past`) into an identical path-only URL (`https://api.luma.com/calendar/get-items`), causing `FrontierPipeline` to drop subsequent calendar and profile sweep targets as duplicates.
- **Refinement:** Updated `canonicalise()` so that URLs with `host == "api.luma.com"` preserve their query parameters in sorted order (`urlencode(sorted(parse_qsl(parsed.query)))`). This guarantees unique frontier keys per calendar/profile API target while preserving idempotency and canonical deduplication.

## 9. Scrapy DepthMiddleware vs Graph DAG Depth
- **Issue:** Scrapy's built-in `DepthMiddleware` increments `response.meta['depth']` by 1 on every HTTP request, including subsequent pagination cursor requests within a single target sweep. As a result, page 2 of a depth-0 target was evaluated as `depth=2`, triggering premature depth cutoff (`depth >= max_depth`) on snowball relation enqueuing.
- **Refinement:** The crawler DAG depth is authoritatively tracked via `target.depth` in `CrawlTarget` and passed via `target_depth` in request metadata. Paginating sweeps maintain the target's true graph depth rather than conflating request pagination page counts with DAG traversal depth.


