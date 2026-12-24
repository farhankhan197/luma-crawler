# Architecture & Scaling Guide

## 1. Archive Uncompressed `raw_json` (~670 MB -> ~25-31 MB)

`lumacrawl_event.raw_json` accounts for ~93% of the event table (~206 MB), and `lumacrawl_host.raw_json` accounts for ~72% (~9 MB).

To inspect what can be archived (safe dry-run, no writes):

```powershell
python manage.py archive_raw_json
```

To write verified `.jsonl.gz` archives to `exports/archives/` and clear the blobs from the hot database (stop active crawls first before running `--vacuum`):

```powershell
python manage.py archive_raw_json --apply --vacuum
```

## 2. Concurrent Crawling Lanes (PostgreSQL)

SQLite allows only one active writer (`active_slot` lock). Once moved to PostgreSQL (`DATABASE_URL=postgresql://...` in `.env` or via `docker-compose.yml`), split crawling into two lanes with a shared rate limiter:

| Lane | Command | Purpose | Typical Throughput |
| :--- | :--- | :--- | :--- |
| Fast API sweeps | `manage.py crawl_luma --only upcoming` / `--only calendars` / `--only hosts` | Pulls 14-20 events per API call | ~600 items/min |
| HTML detail enrichment | `manage.py crawl_luma --only event_pages` | Fetches descriptions & full metadata for partial events | ~15-20 pages/min |

## 3. Pre-Go-Live Security Checklist

Before exposing `https://luma.farhankhan.site` publicly via Cloudflare Tunnel:
- Set `DISABLE_2FA=False` (or remove it) in `.env`
- Set `DJANGO_DEBUG=False`
- Confirm `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, and `USE_PROXY_SSL_HEADER=True`
- Keep `ALLOW_LIVE_MODE=false` until ready for live publishing
