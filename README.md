# Luma Event Crawler

A Django + Scrapy crawler that discovers public Luma events by walking the host-graph: seeds lead to events, events lead to hosts, and hosts lead to their other events and co-hosts, until no unseen node remains.

## ⚠️ Compliance — Read Before Running

**Before running a full crawl:**

1. **Review `robots.txt`**: Check [https://luma.com/robots.txt](https://luma.com/robots.txt) and confirm no planned URL patterns are disallowed. The crawler sets `ROBOTSTXT_OBEY = True` and will respect it automatically, but you should review and log any `Disallow` rules.

2. **Terms of Service**: Review [Luma's Terms of Service](https://lu.ma/legal/terms). Confirm that bulk automated collection for research purposes is acceptable before starting a full run. This project collects only publicly visible, logged-out data.

3. **People data**: Hosts may be private individuals. The crawler stores only fields Luma publishes on public profile pages. Use `manage.py exclude_host <slug>` to remove any host's data and block re-collection.

4. **Rate limits**: The crawler uses polite settings by default (1.5s delay, max 2 concurrent requests per domain, AutoThrottle). These are requirements, not suggestions.

---

## Stack

| Component | Choice |
|-----------|--------|
| Language | Python 3.12 |
| Web / ORM | Django 5.x |
| Crawler | Scrapy 2.11+ |
| HTML parsing | BeautifulSoup4 + lxml (for `__NEXT_DATA__` extraction only) |
| Database | PostgreSQL 15+ (SQLite for dev) |
| Config | django-environ + `.env` |
| Tests | pytest + pytest-django |

---

## Quick Start

### 1. Prerequisites

```bash
python --version  # 3.12+
pip install -r requirements.txt
```

### 2. Configure

```bash
cp .env.example .env
# Edit .env — set CRAWLER_CONTACT_EMAIL at minimum
```

### 3. Database

**With Docker (recommended):**
```bash
docker-compose up -d db
```

**SQLite (dev only):**
```bash
# Edit .env: DATABASE_URL=sqlite:///db.sqlite3
```

### 4. Migrate

```bash
python manage.py migrate
```

### 5. Step Zero — Discover real payload shapes

```bash
# Edit scratch/fetch_fixtures.py with real event/host URLs you find manually
python scratch/fetch_fixtures.py
# Then review docs/luma_payloads.md and update parsers if field paths differ
```

### 6. Seed the frontier

```bash
python manage.py seed_frontier
# Optional: add known calendar/host URLs
python manage.py seed_frontier --seeds extra_seeds.txt
```

### 7. Run the crawler

```bash
# Polite test run (20 pages max)
python manage.py crawl_luma --max-pages 20 --dry-run

# Real run with city filter
python manage.py crawl_luma --city sf --max-depth 5

# Full run (confirm compliance first!)
python manage.py crawl_luma
```

### 8. Check stats

```bash
python manage.py crawl_stats
```

---

## Management Commands

| Command | Purpose |
|---------|---------|
| `seed_frontier [--seeds file]` | Seed from discover + optional file |
| `load_proxies <csv>` | Import and filter proxy CSV |
| `check_proxies` | Health-check active proxies |
| `crawl_luma [options]` | Run the spider |
| `crawl_stats` | Print status counts, saturation trend |
| `export_events [--format csv\|jsonl] [--city] [--from] [--to]` | Export events |
| `exclude_host <slug>` | Clear profile, block re-collection |
| `purge_host <slug>` | Also delete all their events |

### `crawl_luma` options

| Flag | Default | Description |
|------|---------|-------------|
| `--max-depth N` | 10 | Max crawl depth |
| `--max-pages N` | 0 (unlimited) | Stop after N pages |
| `--city <slug>` | — | Filter to a city slug |
| `--only events\|hosts` | — | Only crawl events or hosts |
| `--dry-run` | — | Log targets without fetching |

---

## Architecture

```
Frontier (CrawlTarget DB table)
       ↓
Spider idle signal claims batch of pending URLs
       ↓
Scrapy fetches → BlockDetector + ProxyMiddleware
       ↓
HTML → BeautifulSoup extracts <script id="__NEXT_DATA__">
       ↓
JSON → classify_page() → route to parser
       ↓
Item → pipeline upserts Event / Host / EventHost
       ↓
New hosts/events → FrontierPipeline writes back to CrawlTarget
       ↓  (recursion edge)
Repeat until no pending targets remain
```

### Data flow

1. **`seed_frontier`** fetches `luma.com/discover`, reads cities + categories, inserts `CrawlTarget` rows
2. **Spider** claims batches from `CrawlTarget` on idle, marks them `in_progress`
3. **Parsers** extract `__NEXT_DATA__` JSON (primary) with OG/ld+json fallback
4. **Pipelines** upsert `Event`, `Host`, `EventHost` rows atomically
5. **Hosts from events** are enqueued back into the frontier (the recursion)
6. **Crash recovery**: `in_progress` rows > 15 min old revert to `pending` on restart

---

## Proxy Support (Optional)

Proxies are **disabled by default** (`USE_PROXIES=false`). Free proxies are unreliable and the crawler works without them.

To enable:
```bash
# .env
USE_PROXIES=true
PROXY_CSV_PATH=Free_Proxy_List.csv

python manage.py load_proxies Free_Proxy_List.csv
python manage.py check_proxies
```

**Rules:**
- Only elite/anonymous proxies are used (transparent are dropped)
- Only HTTP/HTTPS (no SOCKS)
- 403/429 block signals pause the **whole crawl**, not just the proxy
- Using proxies never raises requests-per-second above the global limit

---

## Self-Learning Behaviours

| Behaviour | Signal | Effect |
|-----------|--------|--------|
| Host yield scoring | New events/crawl | High-yield hosts get higher priority |
| Adaptive re-crawl | Page changed? | Interval halves on change, doubles on no-change |
| Seed expansion | New city/category slugs in payloads | Auto-inserted as seeds |
| Schema drift watch | Missing field paths | Crawl pauses if >20% of pages miss expected path |
| Parser fallback | Primary parser fails | Falls back to API JSON → OG tags → ld+json |

---

## Running Tests

```bash
# SQLite for tests (no Postgres needed)
DATABASE_URL=sqlite:///test.sqlite3 pytest tests/ -v
```

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | (required) | Postgres or SQLite URL |
| `CRAWLER_CONTACT_EMAIL` | (required) | Used in User-Agent header |
| `DJANGO_SECRET_KEY` | (required in prod) | Django secret key |
| `USE_PROXIES` | `false` | Enable proxy rotation |
| `PROXY_CSV_PATH` | `proxies.csv` | Path to proxy CSV |
| `PROXY_HEALTHCHECK_URL` | `https://httpbin.org/ip` | Health check target |
| `CRAWL_MAX_CONCURRENCY` | `4` | Max concurrent Scrapy requests |
| `CRAWL_START_DELAY` | `1.5` | AutoThrottle start delay (seconds) |
| `RECRAWL_FUTURE_HOURS` | `24` | Re-crawl future events every N hours |
| `HOST_YIELD_DECAY` | `0.9` | EMA alpha for host yield scoring |
| `SCHEMA_DRIFT_THRESHOLD` | `0.20` | Fraction of pages before drift alert |
| `RECRAWL_MIN_HOURS` | `6` | Minimum adaptive re-crawl interval |
| `RECRAWL_MAX_DAYS` | `30` | Maximum adaptive re-crawl interval |
| `FRONTIER_BATCH_SIZE` | `100` | Targets claimed per spider idle cycle |
| `STALE_THRESHOLD_MINUTES` | `15` | Reset in_progress older than this |

---

## Coverage Caveat

> "Every event on Luma" is a target, not a guarantee. Luma has no public sitemap or keyword search (search returns HTTP 401), so coverage depends on how well the seed list and the host graph reach. Track `crawl_stats` saturation metrics rather than assuming full coverage. When new events/hosts per 100 pages approaches zero, the reachable graph from current seeds is exhausted.

---

## Licence

This project is for research purposes only. The owner is responsible for ensuring compliance with Luma's Terms of Service before running any collection at scale.
