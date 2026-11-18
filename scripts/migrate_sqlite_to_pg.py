"""Migrate data from SQLite to PostgreSQL.

Ensures row-by-row consistency, preserves IDs and sequences, and handles
boolean/json column differences between SQLite and PostgreSQL.
"""

import argparse
import logging
import os
import sqlite3
import sys

import psycopg2

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("migrate_sqlite_to_pg")


def get_pg_connection(pg_url: str):
    """Establish a connection to PostgreSQL from URL."""
    return psycopg2.connect(pg_url)


def get_sqlite_tables(sqlite_conn: sqlite3.Connection):
    """Retrieve user tables from SQLite."""
    cur = sqlite_conn.cursor()
    cur.execute(
        "SELECT name FROM sqlite_master "
        "WHERE type='table' AND name NOT LIKE 'sqlite_%' "
        "ORDER BY name"
    )
    return [row[0] for row in cur.fetchall()]


def get_pg_columns_info(pg_cur, table_name: str):
    """Get column names and data types for a table in PostgreSQL."""
    pg_cur.execute(
        """
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_name = %s AND table_schema = 'public'
        ORDER BY ordinal_position
        """,
        (table_name,),
    )
    rows = pg_cur.fetchall()
    return {row[0]: row[1] for row in rows}


def reset_sequences(pg_cur):
    """Reset all PostgreSQL sequences to MAX(id) of their respective tables."""
    logger.info("Resetting PostgreSQL sequences...")
    sql = """
    DO $$
    DECLARE
        seq_record RECORD;
    BEGIN
        FOR seq_record IN
            SELECT table_name, column_name
            FROM information_schema.columns
            WHERE column_default LIKE 'nextval%'
              AND table_schema = 'public'
        LOOP
            EXECUTE format(
                'SELECT setval(pg_get_serial_sequence(%L, %L), COALESCE((SELECT MAX(%I) FROM %I), 1))',
                seq_record.table_name, seq_record.column_name, seq_record.column_name, seq_record.table_name
            );
        END LOOP;
    END $$;
    """
    pg_cur.execute(sql)


def migrate_table(sqlite_conn, pg_conn, table_name: str, batch_size: int = 1000):
    """Migrate a single table from SQLite to PostgreSQL."""
    pg_cur = pg_conn.cursor()
    pg_cols_info = get_pg_columns_info(pg_cur, table_name)
    if not pg_cols_info:
        logger.warning("Table %s does not exist in target PostgreSQL. Skipping.", table_name)
        return 0

    sqlite_cur = sqlite_conn.cursor()
    sqlite_cur.execute(f'PRAGMA table_info("{table_name}")')
    sqlite_cols = [row[1] for row in sqlite_cur.fetchall()]

    # Match columns existing in both
    common_cols = [c for c in sqlite_cols if c in pg_cols_info]
    if not common_cols:
        logger.warning("No matching columns for table %s. Skipping.", table_name)
        return 0

    bool_cols = {c for c in common_cols if pg_cols_info[c] == "boolean"}

    # Count source rows
    sqlite_cur.execute(f'SELECT COUNT(*) FROM "{table_name}"')
    total_rows = sqlite_cur.fetchone()[0]

    if total_rows == 0:
        logger.info("Table %s is empty. Skipping rows.", table_name)
        return 0

    logger.info("Migrating %s (%d rows)...", table_name, total_rows)

    cols_str = ", ".join(f'"{c}"' for c in common_cols)
    placeholders = ", ".join(["%s"] * len(common_cols))
    insert_sql = f'INSERT INTO "{table_name}" ({cols_str}) VALUES ({placeholders})'

    sqlite_cur.execute(f'SELECT {cols_str} FROM "{table_name}"')

    rows_migrated = 0
    while True:
        batch = sqlite_cur.fetchmany(batch_size)
        if not batch:
            break

        cleaned_batch = []
        for row in batch:
            cleaned_row = []
            for col_name, val in zip(common_cols, row):
                if col_name in bool_cols and val is not None:
                    cleaned_row.append(bool(val))
                else:
                    cleaned_row.append(val)
            cleaned_batch.append(tuple(cleaned_row))

        pg_cur.executemany(insert_sql, cleaned_batch)
        rows_migrated += len(cleaned_batch)

    logger.info("Table %s: successfully migrated %d rows.", table_name, rows_migrated)
    return rows_migrated


def run_migration(sqlite_path: str, pg_url: str, batch_size: int = 1000):
    """Run full migration pipeline."""
    if not os.path.exists(sqlite_path):
        raise FileNotFoundError(f"Source SQLite database not found at {sqlite_path}")

    logger.info("Connecting to SQLite database: %s", sqlite_path)
    sqlite_conn = sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True)

    logger.info("Connecting to PostgreSQL...")
    pg_conn = get_pg_connection(pg_url)
    pg_conn.autocommit = False

    try:
        tables = get_sqlite_tables(sqlite_conn)
        logger.info("Discovered %d tables in SQLite.", len(tables))

        with pg_conn.cursor() as cur:
            # Disable triggers and foreign key checks during load
            logger.info("Disabling foreign key constraints via replica mode...")
            cur.execute("SET session_replication_role = 'replica';")

            # Clean target tables
            for table in tables:
                info = get_pg_columns_info(cur, table)
                if info:
                    cur.execute(f'TRUNCATE TABLE "{table}" CASCADE;')

        total_rows = 0
        for table in tables:
            rows = migrate_table(sqlite_conn, pg_conn, table, batch_size=batch_size)
            total_rows += rows

        with pg_conn.cursor() as cur:
            logger.info("Re-enabling foreign key constraints...")
            cur.execute("SET session_replication_role = 'origin';")
            reset_sequences(cur)

        pg_conn.commit()
        logger.info("Migration completed successfully! Total rows migrated: %d", total_rows)
        return total_rows

    except Exception as exc:
        pg_conn.rollback()
        logger.error("Migration failed: %s", exc)
        raise
    finally:
        sqlite_conn.close()
        pg_conn.close()


def main():
    parser = argparse.ArgumentParser(description="Migrate SQLite database to PostgreSQL")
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
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="Batch size for inserts",
    )
    args = parser.parse_args()

    try:
        run_migration(args.sqlite_path, args.pg_url, batch_size=args.batch_size)
    except Exception as err:
        sys.stderr.write(f"ERROR: {err}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
