"""Tests for SQLite to PostgreSQL migration and verification tooling (REQ-007-02, AC-007-02)."""

import sqlite3

import pytest

from scripts.verify_pg_migration import verify_migration


@pytest.mark.django_db
def test_verify_pg_migration_detects_mismatch(tmp_path, monkeypatch):
    """Ensure verify_pg_migration detects mismatched row counts or missing tables."""
    sqlite_db = tmp_path / "test_source.sqlite3"
    conn = sqlite3.connect(sqlite_db)
    cur = conn.cursor()
    cur.execute("CREATE TABLE test_table (id INTEGER PRIMARY KEY, name TEXT);")
    cur.execute("INSERT INTO test_table (name) VALUES ('row1'), ('row2');")
    conn.commit()
    conn.close()

    # Mock psycopg2 to simulate mismatch
    class MockPgCursor:
        def __init__(self):
            self.calls = []

        def execute(self, query, params=None):
            self.calls.append((query, params))

        def fetchone(self):
            last_query = self.calls[-1][0]
            if "information_schema.tables" in last_query:
                return (1,)  # table exists
            if "COUNT(*)" in last_query:
                return (1,)  # only 1 row in PG vs 2 in SQLite
            return (0,)

        def fetchall(self):
            return []

    class MockPgConnection:
        def cursor(self):
            return MockPgCursor()

        def close(self):
            pass

    import psycopg2
    monkeypatch.setattr(psycopg2, "connect", lambda *args, **kwargs: MockPgConnection())

    passed = verify_migration(str(sqlite_db), "postgresql://mock:5432/mock_db")
    assert passed is False


@pytest.mark.django_db
def test_verify_pg_migration_passes_on_matching_counts(tmp_path, monkeypatch):
    """Ensure verify_pg_migration passes when counts match."""
    sqlite_db = tmp_path / "test_source.sqlite3"
    conn = sqlite3.connect(sqlite_db)
    cur = conn.cursor()
    cur.execute("CREATE TABLE sample_data (id INTEGER PRIMARY KEY, val TEXT);")
    cur.execute("INSERT INTO sample_data (val) VALUES ('a'), ('b'), ('c');")
    conn.commit()
    conn.close()

    class MockPgCursor:
        def __init__(self):
            self.calls = []

        def execute(self, query, params=None):
            self.calls.append((query, params))

        def fetchone(self):
            last_query = self.calls[-1][0]
            if "information_schema.tables" in last_query:
                return (1,)
            if "COUNT(*)" in last_query:
                return (3,)  # exactly 3 rows
            return (0,)

        def fetchall(self):
            return []

    class MockPgConnection:
        def cursor(self):
            return MockPgCursor()

        def close(self):
            pass

    import psycopg2
    monkeypatch.setattr(psycopg2, "connect", lambda *args, **kwargs: MockPgConnection())

    passed = verify_migration(str(sqlite_db), "postgresql://mock:5432/mock_db")
    assert passed is True
