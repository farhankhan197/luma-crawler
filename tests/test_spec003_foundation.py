"""Database foundation acceptance tests for Spec 003."""

import pytest
from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.backends.sqlite3.base import DatabaseWrapper
from django.test import TestCase

from lumacrawl.migration_helpers import classify_legacy_host_target
from lumacrawl.models import CrawlRun, CrawlTarget


class CrawlRunConstraintTests(TestCase):
    def test_database_allows_only_one_active_run(self):
        """AC-003-02: a database constraint prevents two active crawl runs."""
        CrawlRun.objects.create(status="running", active_slot=1)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CrawlRun.objects.create(status="queued", active_slot=1)

        self.assertEqual(CrawlRun.objects.filter(active_slot=1).count(), 1)


class SQLiteConcurrencySettingsTests:
    def test_each_sqlite_connection_uses_wal_and_busy_timeout(self, tmp_path):
        """AC-003-01: SQLite connections enable WAL and a configured busy timeout."""
        if connection.vendor != "sqlite":
            pytest.skip("SQLite concurrency settings apply only to SQLite.")

        database_settings = dict(settings.DATABASES["default"])
        database_settings["NAME"] = str(tmp_path / "wal-test.sqlite3")
        database = DatabaseWrapper(database_settings, alias="spec003_wal_test")
        try:
            with database.cursor() as cursor:
                cursor.execute("PRAGMA journal_mode")
                journal_mode = cursor.fetchone()[0]
                cursor.execute("PRAGMA busy_timeout")
                busy_timeout = cursor.fetchone()[0]
        finally:
            database.close()

        assert journal_mode.casefold() == "wal"
        assert busy_timeout >= 1000


class CrawlTargetKindMigrationTests(TestCase):
    def test_legacy_host_target_uses_linked_host_kind_first(self):
        """AC-003-08: a linked Host.kind takes precedence over URL shape."""
        self.assertEqual(
            classify_legacy_host_target(
                luma_id="cal-1",
                url="https://luma.com/user/a-calendar-slug",
                host_kinds={"cal-1": "calendar"},
            ),
            CrawlTarget.KIND_HOST_CALENDAR,
        )

    def test_legacy_host_target_falls_back_to_url_shape(self):
        """AC-003-08: unlinked legacy targets classify from route shape."""
        self.assertEqual(
            classify_legacy_host_target(
                luma_id="",
                url="https://luma.com/user/sample",
                host_kinds={},
            ),
            CrawlTarget.KIND_HOST_PROFILE,
        )
        self.assertEqual(
            classify_legacy_host_target(
                luma_id="",
                url="https://luma.com/calendar/sample",
                host_kinds={},
            ),
            CrawlTarget.KIND_HOST_CALENDAR,
        )

    def test_unclassifiable_target_is_reported_as_ambiguous(self):
        """AC-003-08: migration does not silently guess an unknown target kind."""
        self.assertIsNone(
            classify_legacy_host_target(
                luma_id="missing-host",
                url="https://luma.com/unrecognized-route/sample",
                host_kinds={},
            )
        )
