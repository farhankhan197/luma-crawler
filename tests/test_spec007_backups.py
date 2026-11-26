"""Tests for Spec 007: Nightly backups, S3/local destination, retention, and restore (REQ-007-03, AC-007-03)."""

import os
from datetime import datetime, timedelta

import pytest

from lumacrawl.backups import (
    create_database_backup,
    list_backups,
    prune_backups,
    restore_database_backup,
)


@pytest.fixture
def backup_dir(tmp_path):
    dest = tmp_path / "backups"
    dest.mkdir()
    return str(dest)


@pytest.mark.django_db
def test_create_and_restore_backup(backup_dir, monkeypatch):
    """AC-007-03: Given a nightly backup, when restored to a scratch db, row counts match."""
    from django.db import connection
    is_pg = connection.vendor == "postgresql"

    # Create backup
    info = create_database_backup(destination_dir=backup_dir)
    assert os.path.exists(info["filepath"])
    assert info["size"] > 0
    assert info["sha256"]

    # Verify backup listing
    backups = list_backups(destination_dir=backup_dir)
    assert len(backups) == 1
    assert backups[0]["filename"] == os.path.basename(info["filepath"])

    if is_pg:
        import psycopg2
        from django.conf import settings
        target_db = "test_luma_restore_verify"
        cfg = settings.DATABASES["default"]
        try:
            res = restore_database_backup(info["filepath"], target_db_path=target_db)
            assert res["success"] is True
            assert res["restored_db"] == target_db
            assert res["row_counts"]["accounts_instagrampage"] == info["row_counts"]["accounts_instagrampage"]
            assert res["row_counts"]["lumacrawl_post"] == info["row_counts"]["lumacrawl_post"]
        finally:
            conn = psycopg2.connect(
                dbname="postgres",
                user=cfg.get("USER") or None,
                password=cfg.get("PASSWORD") or None,
                host=cfg.get("HOST") or None,
                port=cfg.get("PORT") or None,
            )
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute(f'DROP DATABASE IF EXISTS "{target_db}"')
            conn.close()
    else:
        # Restore into scratch database
        scratch_db = os.path.join(backup_dir, "scratch_restore.sqlite3")
        res = restore_database_backup(info["filepath"], target_db_path=scratch_db)
        assert res["success"] is True
        assert os.path.exists(scratch_db)
        assert res["row_counts"]["accounts_instagrampage"] == info["row_counts"]["accounts_instagrampage"]
        assert res["row_counts"]["lumacrawl_post"] == info["row_counts"]["lumacrawl_post"]


@pytest.mark.django_db
def test_backup_retention_policy(backup_dir):
    """REQ-007-03: Keeps 14 daily and 8 weekly copies; older ones pruned."""
    now = datetime(2026, 11, 18, 12, 0, 0)
    # Generate 30 daily backup mock files (both sqlite3 and pgdump)
    for ext in ("sqlite3", "pgdump"):
        sub_dir = os.path.join(backup_dir, ext)
        os.makedirs(sub_dir, exist_ok=True)
        for day in range(30):
            dt = now - timedelta(days=day)
            fn = f"luma_backup_{dt.strftime('%Y%m%dT%H%M%SZ')}.{ext}"
            fp = os.path.join(sub_dir, fn)
            with open(fp, "w") as f:
                f.write("mock backup content")

        assert len(os.listdir(sub_dir)) == 30

        pruned = prune_backups(destination_dir=sub_dir, keep_daily=14, keep_weekly=8, reference_date=now)
        remaining = [f for f in os.listdir(sub_dir) if f.startswith("luma_backup_")]

        # 14 daily + weekly kept (up to 22 total)
        assert len(pruned) > 0
        assert len(remaining) <= 22


@pytest.mark.django_db
def test_forced_backup_failure_raises_alert(backup_dir, monkeypatch):
    """AC-007-03: A forced backup failure logs and raises an alert."""
    alerts = []

    def mock_send_alert(kind, title, message, **kwargs):
        alerts.append({"kind": kind, "title": title, "message": message})

    monkeypatch.setattr("lumacrawl.backups.send_alert", mock_send_alert)

    # Force failure by passing invalid destination directory
    invalid_dest = "/non/existent/read/only/path"
    if os.name == "nt":
        invalid_dest = "Z:\\non_existent_drive_xyz\\backups"

    with pytest.raises(Exception):
        create_database_backup(destination_dir=invalid_dest)

    assert len(alerts) >= 1
    assert alerts[0]["kind"] == "backup_failed"
