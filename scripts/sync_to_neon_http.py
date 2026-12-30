"""Incremental sync from local PostgreSQL 17 to Neon Postgres over HTTPS (port 443).

Works even on networks that block outbound port 5432.
Only upserts rows newer than the current Neon state (events, hosts, event-host links,
crawl runs), so syncs stay fast and well within Neon free-tier compute/storage limits.

Usage:
    python scripts/sync_to_neon_http.py

Reads NEON_DATABASE_URL from environment, or DATABASE_URL_UNPOOLED from --env-file.
"""
import argparse
import json
import os
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import psycopg2
import requests


def load_neon_url(env_file: str | None) -> str:
    url = os.environ.get("NEON_DATABASE_URL", "").strip()
    if url:
        return url
    candidates = []
    if env_file:
        candidates.append(Path(env_file))
    candidates.extend([
        Path(".env.neon"),
        Path(".env.production.local"),
    ])
    for p in candidates:
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.startswith(("DATABASE_URL_UNPOOLED=", "NEON_DATABASE_URL=")):
                val = line.split("=", 1)[1].strip().strip('"').strip("'")
                if val:
                    return val
    raise SystemExit("NEON_DATABASE_URL not set and no env file with DATABASE_URL_UNPOOLED found.")


def sql_literal(val) -> str:
    if val is None:
        return "NULL"
    if isinstance(val, bool):
        return "TRUE" if val else "FALSE"
    if isinstance(val, (int, float, Decimal)):
        return str(val)
    if isinstance(val, (datetime, date)):
        return "'" + val.isoformat().replace("'", "''") + "'"
    if isinstance(val, (dict, list)):
        return "'" + json.dumps(val, ensure_ascii=False).replace("'", "''") + "'"
    if isinstance(val, (bytes, memoryview)):
        return "'\\x" + bytes(val).hex() + "'"
    if isinstance(val, UUID):
        return f"'{val}'"
    return "'" + str(val).replace("\x00", "").replace("'", "''") + "'"


class NeonClient:
    def __init__(self, conn_url: str):
        host = conn_url.split("@")[1].split("/")[0]
        self.endpoint = f"https://{host}/sql"
        self.headers = {"Neon-Connection-String": conn_url, "Content-Type": "application/json"}

    def sql(self, query: str, retries: int = 4) -> dict:
        last_err = None
        for attempt in range(retries):
            try:
                r = requests.post(self.endpoint, headers=self.headers, json={"query": query}, timeout=120)
                if r.status_code == 200:
                    return r.json()
                if r.status_code >= 500 or r.status_code == 429:
                    time.sleep(1.5 * (attempt + 1))
                    last_err = RuntimeError(f"Neon SQL {r.status_code}: {r.text[:200]}")
                    continue
                raise RuntimeError(f"Neon SQL {r.status_code}: {r.text[:300]}")
            except (requests.ConnectionError, requests.Timeout) as e:
                last_err = e
                time.sleep(1.5 * (attempt + 1))
        raise last_err


def sync_table(cur, neon: NeonClient, table: str, where_sql: str, conflict_col: str, update_cols: list[str], batch_size: int = 200) -> int:
    cur.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s AND is_generated='NEVER' ORDER BY ordinal_position",
        (table,),
    )
    cols = [r[0] for r in cur.fetchall()]
    col_list = ", ".join(f'"{c}"' for c in cols)
    cur.execute(f'SELECT {col_list} FROM public."{table}" {where_sql}')
    total = 0
    while True:
        rows = cur.fetchmany(batch_size)
        if not rows:
            break
        values_sql = ",".join("(" + ",".join(sql_literal(v) for v in row) + ")" for row in rows)
        if update_cols:
            set_clause = ", ".join(f'"{c}" = EXCLUDED."{c}"' for c in update_cols)
            q = f'INSERT INTO public."{table}" ({col_list}) VALUES {values_sql} ON CONFLICT ("{conflict_col}") DO UPDATE SET {set_clause};'
        else:
            q = f'INSERT INTO public."{table}" ({col_list}) VALUES {values_sql} ON CONFLICT DO NOTHING;'
        neon.sql(q)
        total += len(rows)
    return total


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env-file", default=None, help="Path to env file containing DATABASE_URL_UNPOOLED.")
    parser.add_argument("--local-dsn", default=os.environ.get("LOCAL_DATABASE_URL", "postgresql://luma:luma_local_pg_2026@127.0.0.1:5432/luma_crawler"))
    args = parser.parse_args()

    t0 = time.time()
    neon = NeonClient(load_neon_url(args.env_file))
    local_pg = psycopg2.connect(args.local_dsn)
    cur = local_pg.cursor()

    # Watermarks from Neon
    max_host_id = int(neon.sql("SELECT COALESCE(MAX(id), 0) AS m FROM public.lumacrawl_host;")["rows"][0]["m"])
    max_event_id = int(neon.sql("SELECT COALESCE(MAX(id), 0) AS m FROM public.lumacrawl_event;")["rows"][0]["m"])
    max_event_seen = neon.sql("SELECT COALESCE(MAX(last_seen_at), '1970-01-01T00:00:00+00:00') AS m FROM public.lumacrawl_event;")["rows"][0]["m"]
    max_eh_id = int(neon.sql("SELECT COALESCE(MAX(id), 0) AS m FROM public.lumacrawl_eventhost;")["rows"][0]["m"])
    max_run_id = int(neon.sql("SELECT COALESCE(MAX(id), 0) AS m FROM public.lumacrawl_crawlrun;")["rows"][0]["m"])

    # Capture consistent local upper watermarks so concurrent crawler lanes can't cause FK races
    cur.execute("SELECT COALESCE(MAX(id), 0) FROM public.lumacrawl_host")
    snap_host_id = int(cur.fetchone()[0])
    cur.execute("SELECT COALESCE(MAX(id), 0) FROM public.lumacrawl_event")
    snap_event_id = int(cur.fetchone()[0])
    cur.execute("SELECT COALESCE(MAX(id), 0) FROM public.lumacrawl_eventhost")
    snap_eh_id = int(cur.fetchone()[0])

    # 1. Sync new hosts in two passes (self-referencing FK personal_calendar_id)
    cur.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='lumacrawl_host' ORDER BY ordinal_position"
    )
    host_cols = [r[0] for r in cur.fetchall()]
    pc_idx = host_cols.index("personal_calendar_id") if "personal_calendar_id" in host_cols else None
    host_col_list = ", ".join(f'"{c}"' for c in host_cols)
    cur.execute(f'SELECT {host_col_list} FROM public.lumacrawl_host WHERE id > {max_host_id} AND id <= {snap_host_id} ORDER BY id')
    n_hosts = 0
    pc_links = []
    while True:
        rows = cur.fetchmany(200)
        if not rows:
            break
        cleaned_rows = []
        for row in rows:
            r = list(row)
            if pc_idx is not None and r[pc_idx] is not None:
                pc_links.append((r[host_cols.index("id")], r[pc_idx]))
                r[pc_idx] = None
            cleaned_rows.append(tuple(r))
        values_sql = ",".join("(" + ",".join(sql_literal(v) for v in row) + ")" for row in cleaned_rows)
        neon.sql(f'INSERT INTO public.lumacrawl_host ({host_col_list}) VALUES {values_sql} ON CONFLICT DO NOTHING;')
        n_hosts += len(rows)
    for i in range(0, len(pc_links), 200):
        chunk = pc_links[i : i + 200]
        vals = ",".join(f"({int(hid)}, {int(pcid)})" for hid, pcid in chunk)
        neon.sql(
            f"UPDATE public.lumacrawl_host h SET personal_calendar_id = v.pcid "
            f"FROM (VALUES {vals}) AS v(hid, pcid) "
            f"WHERE h.id = v.hid AND EXISTS (SELECT 1 FROM public.lumacrawl_host p WHERE p.id = v.pcid);"
        )
    print(f"  [OK] lumacrawl_host      +{n_hosts:,} new ({len(pc_links)} personal_calendar links)", flush=True)

    # 2. Sync new OR updated events bounded to snapshot IDs
    ev_update_cols = [
        "name", "description", "description_status", "start_at", "end_at", "timezone",
        "cover_url", "location_type", "venue_name", "address", "city", "region", "country",
        "lat", "lng", "is_free", "price_min", "price_max", "currency", "ticket_types",
        "capacity", "is_sold_out", "requires_approval", "categories", "tags", "content_hash",
        "is_removed", "is_partial", "last_seen_at", "calendar_id",
    ]
    n_events = sync_table(
        cur, neon, "lumacrawl_event",
        f"WHERE (id > {max_event_id} OR last_seen_at > '{max_event_seen}') AND id <= {snap_event_id} AND (calendar_id IS NULL OR calendar_id <= {snap_host_id}) ORDER BY id",
        "id", ev_update_cols, batch_size=150,
    )
    print(f"  [OK] lumacrawl_event     +{n_events:,} new/updated", flush=True)

    # 3. Also sync country='IN' backfill for events that were blank on Neon
    blank_rows = neon.sql("SELECT id FROM public.lumacrawl_event WHERE TRIM(COALESCE(country, '')) = '';")["rows"]
    blank_ids = [int(r["id"]) for r in blank_rows]
    n_country = 0
    if blank_ids:
        cur.execute("SELECT id FROM public.lumacrawl_event WHERE id = ANY(%s) AND country = 'IN'", (blank_ids,))
        to_mark = [r[0] for r in cur.fetchall()]
        for i in range(0, len(to_mark), 500):
            chunk = ",".join(str(x) for x in to_mark[i : i + 500])
            neon.sql(f"UPDATE public.lumacrawl_event SET country = 'IN' WHERE id IN ({chunk});")
            n_country += len(to_mark[i : i + 500])
    print(f"  [OK] country='IN' patch  +{n_country:,} events updated", flush=True)

    # 4. Sync new event-host links with FK-safe EXISTS guard on Neon
    cur.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='lumacrawl_eventhost' ORDER BY ordinal_position"
    )
    eh_cols = [r[0] for r in cur.fetchall()]
    eh_col_list = ", ".join(f'"{c}"' for c in eh_cols)
    cur.execute(f'SELECT {eh_col_list} FROM public.lumacrawl_eventhost WHERE id > {max_eh_id} AND id <= {snap_eh_id} ORDER BY id')
    n_eh = 0
    while True:
        rows = cur.fetchmany(400)
        if not rows:
            break
        values_sql = ",".join("(" + ",".join(sql_literal(v) for v in row) + ")" for row in rows)
        v_cols = ", ".join(f'"{c}"' for c in eh_cols)
        q = (
            f'INSERT INTO public.lumacrawl_eventhost ({eh_col_list}) '
            f'SELECT {v_cols} FROM (VALUES {values_sql}) AS v({v_cols}) '
            f'WHERE EXISTS (SELECT 1 FROM public.lumacrawl_event e WHERE e.id = v.event_id) '
            f'AND EXISTS (SELECT 1 FROM public.lumacrawl_host h WHERE h.id = v.host_id) '
            f'ON CONFLICT DO NOTHING;'
        )
        neon.sql(q)
        n_eh += len(rows)
    print(f"  [OK] lumacrawl_eventhost +{n_eh:,} new", flush=True)

    # 5. Sync crawl runs (new or status updates)
    n_runs = sync_table(
        cur, neon, "lumacrawl_crawlrun",
        f"WHERE id >= {max(1, max_run_id - 2)} ORDER BY id",
        "id", ["status", "finished_at", "stats", "heartbeat_at", "active_slot"], batch_size=50,
    )
    print(f"  [OK] lumacrawl_crawlrun  +{n_runs:,} upserted", flush=True)

    # 6. Reset sequences for synced tables
    for tbl in ("lumacrawl_host", "lumacrawl_event", "lumacrawl_eventhost", "lumacrawl_crawlrun"):
        mx = int(neon.sql(f'SELECT COALESCE(MAX(id), 1) AS m FROM public."{tbl}";')["rows"][0]["m"])
        neon.sql(f"SELECT setval('{tbl}_id_seq', {mx}, true);")

    # 7. Final summary
    summary = neon.sql("""
        SELECT pg_size_pretty(pg_database_size(current_database())) AS sz,
               (SELECT count(*) FROM public.lumacrawl_event) AS events,
               (SELECT count(*) FROM public.lumacrawl_event WHERE TRIM(COALESCE(description,'')) != '') AS descs,
               (SELECT count(*) FROM public.lumacrawl_host) AS hosts;
    """)["rows"][0]
    print(f"\nSYNC DONE in {time.time() - t0:.1f}s -> Neon: {summary['sz']} | {int(summary['events']):,} events | {int(summary['descs']):,} descriptions | {int(summary['hosts']):,} hosts")
    local_pg.close()


if __name__ == "__main__":
    main()
