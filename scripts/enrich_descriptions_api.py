"""Fast event description enricher using Luma's public JSON API.

Hits https://api.luma.com/event/get?event_api_id={luma_id} (~23 KB JSON, ~0.7s)
instead of full Next.js HTML pages, reusing crawler.parsers.event._rich_text_to_plain.

Prioritizes:
  1. Upcoming India events
  2. Past India events
  3. Remaining events

Runs politely with bounded concurrency, automatic 429/5xx backoff, and updates
last_seen_at so scripts/sync_to_neon_http.py syncs enriched rows automatically.
"""
import argparse
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg2
import requests

from crawler.parsers.event import _rich_text_to_plain

USER_AGENT = "LumaResearchCrawler/1.0 (+mailto:farhankhan.code@gmail.com)"
API_URL = "https://api.luma.com/event/get"

_tls = threading.local()
_pause_lock = threading.Lock()
_pause_until = 0.0


def _session() -> requests.Session:
    if not hasattr(_tls, "session"):
        s = requests.Session()
        s.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
        _tls.session = s
    return _tls.session


def _respect_backoff():
    with _pause_lock:
        wait = _pause_until - time.time()
    if wait > 0:
        time.sleep(wait)


def _trigger_backoff(seconds: float):
    global _pause_until
    with _pause_lock:
        _pause_until = max(_pause_until, time.time() + seconds)


def fetch_event(row: tuple[int, str, str]) -> tuple[int, str, str, dict | None]:
    pk, luma_id, url = row
    sess = _session()
    for attempt in range(3):
        _respect_backoff()
        try:
            r = sess.get(API_URL, params={"event_api_id": luma_id}, timeout=20)
            if r.status_code == 200:
                return (pk, luma_id, "ok", r.json())
            if r.status_code == 429:
                wait = min(60.0, 5.0 * (attempt + 2))
                _trigger_backoff(wait)
                time.sleep(wait)
                continue
            if r.status_code in (404, 403, 410):
                return (pk, luma_id, f"http_{r.status_code}", None)
            if r.status_code >= 500:
                time.sleep(2.0 * (attempt + 1))
                continue
            return (pk, luma_id, f"http_{r.status_code}", None)
        except requests.RequestException:
            time.sleep(2.0 * (attempt + 1))
    return (pk, luma_id, "error", None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=4, help="Concurrent API workers (default: 4).")
    parser.add_argument("--delay", type=float, default=0.15, help="Per-worker pause between requests (seconds).")
    parser.add_argument("--limit", type=int, default=0, help="Max events to enrich (0 = all missing).")
    parser.add_argument("--batch-size", type=int, default=100, help="DB fetch/commit batch size.")
    parser.add_argument("--dsn", default=os.environ.get("DATABASE_URL", "postgresql://luma:luma_local_pg_2026@127.0.0.1:5432/luma_crawler"))
    args = parser.parse_args()

    conn = psycopg2.connect(args.dsn)
    cur = conn.cursor()

    where_sql = """
        WHERE luma_id LIKE 'evt-%'
          AND description_status = 'blank'
          AND TRIM(COALESCE(description, '')) = ''
    """
    order_sql = """
        ORDER BY
          CASE
            WHEN country = 'IN' AND start_at >= NOW() THEN 0
            WHEN country = 'IN' THEN 1
            ELSE 2
          END,
          start_at DESC NULLS LAST,
          id DESC
    """
    limit_sql = f"LIMIT {int(args.limit)}" if args.limit else ""
    cur.execute(f"SELECT id, luma_id, url FROM public.lumacrawl_event {where_sql} {order_sql} {limit_sql}")
    todo = cur.fetchall()
    total = len(todo)
    print(f"Found {total:,} events missing descriptions; starting {args.workers} workers (delay={args.delay}s)...", flush=True)
    if not total:
        return

    t0 = time.time()
    done = got_desc = empty_desc = errors = 0

    for i in range(0, total, args.batch_size):
        batch = todo[i : i + args.batch_size]
        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            def _work(item):
                res = fetch_event(item)
                if args.delay > 0:
                    time.sleep(args.delay)
                return res

            futs = [ex.submit(_work, row) for row in batch]
            updates_event = []
            done_luma_ids = []
            for fut in as_completed(futs):
                pk, luma_id, status, data = fut.result()
                done += 1
                if status == "ok" and isinstance(data, dict):
                    ev = data.get("event") if isinstance(data.get("event"), dict) else {}
                    desc = _rich_text_to_plain(data.get("description_mirror")) or ""
                    desc = desc.strip()
                    raw_url = str(ev.get("url") or "").strip()
                    full_url = f"https://luma.com/{raw_url.lstrip('/')}" if raw_url and not raw_url.startswith("http") else (raw_url or None)
                    geo = ev.get("geo_address_info") if isinstance(ev.get("geo_address_info"), dict) else {}
                    city = (geo.get("city") or geo.get("city_state") or "").strip()[:255] or None
                    country = (geo.get("country_code") or "").strip().upper()[:100] or None
                    if country == "INDIA":
                        country = "IN"
                    if desc:
                        got_desc += 1
                        desc_status = "present"
                    else:
                        empty_desc += 1
                        desc_status = "confirmed_empty"
                    updates_event.append((desc, desc_status, full_url, city, country, pk))
                    done_luma_ids.append(luma_id)
                elif status in ("http_404", "http_410"):
                    updates_event.append(("", "confirmed_empty", None, None, None, pk))
                    done_luma_ids.append(luma_id)
                else:
                    errors += 1

        if updates_event:
            for desc, desc_status, full_url, city, country, pk in updates_event:
                cur.execute(
                    """
                    UPDATE public.lumacrawl_event
                    SET description = CASE WHEN %s != '' THEN %s ELSE description END,
                        description_status = %s,
                        is_partial = FALSE,
                        url = CASE WHEN (url = '' OR url NOT LIKE 'http%%') AND %s IS NOT NULL THEN %s ELSE url END,
                        city = CASE WHEN TRIM(COALESCE(city, '')) = '' AND %s IS NOT NULL THEN %s ELSE city END,
                        country = CASE WHEN TRIM(COALESCE(country, '')) = '' AND %s IS NOT NULL THEN %s ELSE country END,
                        last_seen_at = NOW()
                    WHERE id = %s
                    """,
                    (desc, desc, desc_status, full_url, full_url, city, city, country, country, pk),
                )
        if done_luma_ids:
            cur.execute(
                "UPDATE public.lumacrawl_crawltarget SET status = 'done' WHERE kind = 'event' AND status = 'pending' AND luma_id = ANY(%s)",
                (done_luma_ids,),
            )
        conn.commit()
        elapsed = max(0.1, time.time() - t0)
        rate = done / elapsed * 60.0
        eta_min = (total - done) / max(1.0, rate)
        print(
            f"[{done:,}/{total:,}] desc={got_desc:,} empty={empty_desc:,} err={errors:,} | {rate:.0f} ev/min | ETA {eta_min:.0f}m",
            flush=True,
        )

    conn.close()
    print(f"DONE in {(time.time() - t0)/60.0:.1f}m: desc={got_desc:,}, empty={empty_desc:,}, err={errors:,}")


if __name__ == "__main__":
    main()
