# Spec 003 deviations

- REQ-003-08 type validation follows URL route shape for known routes and then validates the parsed page kind during the crawl. Luma event and calendar pages may share opaque slug routes, so a calendar URL cannot always be proven from the URL alone; the submission remains queued until response parsing, then becomes `type_mismatch` if its detected page kind disagrees. This preserves the required no-mis-typed-target behavior without issuing preflight network requests.
- Schedules accept ISO weekdays, an IANA timezone, and a local time. Nonexistent wall times during timezone daylight-saving transitions are skipped; ambiguous wall times use the first valid fold. The owner requested timezone-aware scheduling but did not specify DST ambiguity handling.
- Scope values use country codes/names, city slugs or URLs, and category slugs or URLs. The default is India with unrestricted Indian cities/categories, matching existing behavior. Event records are filtered by event country and any city/category identity present in parsed page data; when that optional identity is absent, the country boundary still applies and the selected city/category cannot be enforced for that event.
- The proxy health-check command still performs HTTP requests against the configured health-check endpoint. It is an explicit operator command and was not run during this spec; no health-check or live crawl traffic was generated.

## Approved plan corrections (2026-11-17)

- The initial plan draft said only Admin could change crawl scope. This disagreed with `docs/platform-plan.md`, which gives the Scope page to Admin and Scraper Operator and restricts only request-rate-limit edits to Admin. The plan and tasks now follow the platform plan; only rate-limit editing is Admin-only.
- The initial plan described systemd without distinguishing development. Per owner direction, development runs `python manage.py run_scheduler` manually, and systemd is for the server. No cron, Celery, or Redis will be introduced.

These are corrections/additions to the implementation plan, not changes to the approved Spec 003 requirements. Record additional code/source conflicts here before changing behavior.

## Existing proxy comparison before implementation (2026-11-17)

- `load_proxies` already filters imports to `elite`/`anonymous` and `http`/`https`, skips transparent/SOCKS/invalid rows, and seeds the score from CSV uptime counts. No import-rule difference found.
- `ProxyMiddleware` already selects only active HTTP/HTTPS elite/anonymous proxies by weighted score, respects cooldown, and falls back to a direct connection. No selection-rule difference found.
- `check_proxies` already deactivates a proxy after two consecutive failed health checks, but it is a separate command rather than part of run startup. Its query filters by protocol but not anonymity, so a manually inserted transparent row could be health-checked. Address this when proxy work is built last.
- `USE_PROXIES` currently has no explicit false default in `config/settings.py`, and `.env.example` leaves it blank. Make false explicit; ensure the setting stays off unless an operator deliberately enables it.

No proxy code has been changed for this task.
