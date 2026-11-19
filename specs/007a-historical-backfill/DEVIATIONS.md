# Spec 007A: Historical Backfill Crawler — Deviations & Open Items

All deviations, architectural refinements, and open items recorded per owner review instructions.

---

## 1. Stage 2 Live Crawl Trial (OPEN / Pending Owner Written Approval)
- **Requirement:** `Stage 2 Live Trial` (10 calendars, 10 profiles, max 40 requests).
- **Status:** **OPEN / PENDING APPROVAL**.
- **Scope Restriction:** Per safety protocol, strictly no live network crawling or outbound Luma requests execute during Stage 1. All tests and benchmarks execute against recorded local fixtures and scratch databases until written approval is granted.

## 2. Dedicated `cursor_resets` Tracking Field
- **Design Refinement:** Added dedicated field `cursor_resets = models.IntegerField(default=0)` on `CrawlTarget` instead of conflating resets with general network attempt counters (`attempts`).
- **Behavior:** Allows at most 1 cursor reset per target on HTTP 400. Repeated 400s mark the target `STATUS_FAILED` and count toward the 3-error circuit breaker.

## 3. Off-Peak Definition
- **Window:** Defined as 00:00:00 to 06:00:00 UTC (05:30 to 11:30 IST), or when the pending live crawl queue is empty (0 items).
- **Ceiling:** Off-peak backfill rate ceiling is 0.5 RPS; peak backfill rate ceiling is 0.2 RPS. Live crawls always possess network-level priority under the global 1.0 RPS limiter.

## 4. Peak Rate Allocation & Throttling (0.2 RPS Ceiling)
- **Deviation/Refinement:** Historical backfill runs are throttled to a hard maximum ceiling of 0.2 RPS (1 request every 5 seconds) during peak hours (06:00:00 to 23:59:59 UTC).
- **Rationale & Guardrail:** The system operates under a single global rate limiter governed by `RequestRateState(key="global")` with a 1.0 RPS ceiling across all processes. During peak hours, backfill is limited to a 20% batch share and 0.2 RPS ceiling even if the live crawl queue has idle moments, ensuring that live current-event discovery is never starved and Luma API load is minimized. Backfill can only expand up to 0.5 RPS during off-peak hours (00:00 to 06:00 UTC).
