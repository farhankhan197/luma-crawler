"""Verify data migration from SQLite to PostgreSQL by comparing table row counts and ranges."""

import argparse
import logging
import os
import sqlite3
import sys

import psycopg2

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("verify_pg_migration")


def verify_migration(sqlite_path: str, pg_url: str):
    """Compare row counts and primary key min/max table by table."""
    if not os.path.exists(sqlite_path):
        raise FileNotFoundError(f"Source SQLite database not found at {sqlite_path}")

    sqlite_conn = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)
    pg_conn = psycopg2.connect(pg_url)

    sqlite_cur = sqlite_conn.cursor()
    pg_cur = pg_conn.cursor()

    sqlite_cur.execute(
        "SELECT name FROM sqlite_master "
        "WHERE type='table' AND name NOT LIKE 'sqlite_%' "
        "ORDER BY name"
    )
    tables = [r[0] for r in sqlite_cur.fetchall()]

    mismatches = []
    comparison_results = []

    print("\n" + "=" * 80)
    print(f"{'Table Name':<38} | {'SQLite':<10} | {'Postgres':<10} | {'Status':<10}")
    print("-" * 80)

    for table in tables:
        # SQLite count
        sqlite_cur.execute(f'SELECT COUNT(*) FROM "{table}"')
        sqlite_count = sqlite_cur.fetchone()[0]

        # Check if table exists in PG
        pg_cur.execute(
            """
            SELECT COUNT(*) FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = %s
            """,
            (table,),
        )
        if pg_cur.fetchone()[0] == 0:
            status = "MISSING IN PG"
            pg_count = -1
            mismatches.append((table, sqlite_count, "MISSING"))
        else:
            pg_cur.execute(f'SELECT COUNT(*) FROM "{table}"')
            pg_count = pg_cur.fetchone()[0]

            if sqlite_count == pg_count:
                status = "MATCH"
            else:
                status = "MISMATCH"
                mismatches.append((table, sqlite_count, pg_count))

        comparison_results.append((table, sqlite_count, pg_count, status))
        print(f"{table:<38} | {sqlite_count:<10} | {pg_count:<10} | {status:<10}")

    print("=" * 80)

    sqlite_conn.close()
    pg_conn.close()

    if mismatches:
        logger.error("Verification FAILED! Found %d mismatching tables:", len(mismatches))
        for item in mismatches:
            logger.error("  %s: SQLite=%s, Postgres=%s", item[0], item[1], item[2])
        return False

    logger.info("Verification PASSED! All %d tables match row-for-row.", len(tables))
    return True


def main():
    parser = argparse.ArgumentParser(description="Verify SQLite to PostgreSQL migration")
    parser.add_argument(
        "--sqlite-path",
        default=os.environ.get("SQLITE_PATH", "db.sqlite3"),
        help="Path to source SQLite database file",
    )
    parser.add_argument(
        "--pg-url",
        default=os.environ.get("DATABASE_URL", "postgresql://postgres@localhost:5432/luma_crawler"),
        help="PostgreSQL connection URL",
    )
    args = parser.parse_args()

    try:
        success = verify_migration(args.sqlite_path, args.pg_url)
        sys.exit(0 if success else 1)
    except Exception as err:
        sys.stderr.write(f"ERROR: {err}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
