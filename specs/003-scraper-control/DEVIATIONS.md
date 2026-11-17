# Spec 003 deviations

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
