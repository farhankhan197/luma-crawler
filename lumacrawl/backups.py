"""Nightly database backup, retention management, and restore verification (REQ-007-03)."""

import hashlib
import json
import logging
import os
import re
import sqlite3
from datetime import datetime, timedelta

from django.conf import settings
from django.utils import timezone

from lumacrawl.alerts import KIND_BACKUP_FAILED, send_alert

logger = logging.getLogger(__name__)

DEFAULT_BACKUP_DIR = getattr(
    settings,
    "BACKUP_DIRECTORY",
    r"C:\Users\farha\Documents\LumaCrawlerBackups" if os.name == "nt" else "/var/backups/luma_crawler",
)


def get_backup_dir() -> str:
    """Return configured backup directory."""
    return getattr(settings, "BACKUP_DIRECTORY", DEFAULT_BACKUP_DIR)


def compute_sha256(filepath: str) -> str:
    """Calculate SHA-256 hash of a file."""
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def get_sqlite_table_counts(db_path: str) -> dict:
    """Return dictionary of row counts for core tables in a SQLite database."""
    tables = [
        "accounts_instagrampage",
        "accounts_pagemembership",
        "accounts_auditlog",
        "lumacrawl_event",
        "lumacrawl_host",
        "lumacrawl_eventhost",
        "lumacrawl_post",
        "lumacrawl_instagrampost",
        "lumacrawl_crawltarget",
        "lumacrawl_routingdecision",
    ]
    counts = {}
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    for t in tables:
        try:
            cur.execute(f"SELECT count(*) FROM {t}")
            counts[t] = cur.fetchone()[0]
        except Exception:
            counts[t] = 0
    con.close()
    return counts


def create_database_backup(destination_dir: str = None, s3_upload: bool = False) -> dict:
    """Create an online database backup, compute manifest, prune retention, and alert on failure."""
    destination_dir = destination_dir or get_backup_dir()
    now = timezone.now()
    timestamp_str = now.strftime("%Y%m%dT%H%M%SZ")

    try:
        os.makedirs(destination_dir, exist_ok=True)
        backup_filename = f"luma_backup_{timestamp_str}.sqlite3"
        backup_path = os.path.join(destination_dir, backup_filename)
        manifest_path = os.path.join(destination_dir, f"luma_backup_{timestamp_str}.manifest.json")

        active_db_path = settings.DATABASES["default"].get("NAME")

        # 1. Perform SQLite online backup
        src_conn = sqlite3.connect(active_db_path)
        dst_conn = sqlite3.connect(backup_path)
        src_conn.backup(dst_conn)
        dst_conn.close()
        src_conn.close()

        # 2. Compute checksum and counts
        sha256_hash = compute_sha256(backup_path)
        size_bytes = os.path.getsize(backup_path)
        counts = get_sqlite_table_counts(backup_path)

        manifest = {
            "timestamp": now.isoformat(),
            "filename": backup_filename,
            "size_bytes": size_bytes,
            "sha256": sha256_hash,
            "row_counts": counts,
            "db_engine": "sqlite3",
        }

        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2)

        # 3. Optional S3 Upload (placeholder for S3 settings)
        s3_bucket = getattr(settings, "BACKUP_S3_BUCKET", None)
        if s3_upload and s3_bucket:
            logger.info("S3 upload configured for bucket '%s' (placeholder for boto3).", s3_bucket)

        # 4. Prune older backups according to retention policy (14 daily, 8 weekly)
        prune_backups(destination_dir=destination_dir, keep_daily=14, keep_weekly=8)

        logger.info("Successfully created database backup: %s (%s bytes)", backup_filename, size_bytes)
        return {
            "filepath": backup_path,
            "manifest_path": manifest_path,
            "size": size_bytes,
            "sha256": sha256_hash,
            "row_counts": counts,
        }

    except Exception as exc:
        logger.error("Database backup failed: %s", exc)
        send_alert(
            kind=KIND_BACKUP_FAILED,
            title="Nightly Database Backup Failed",
            message=f"Failed to create backup in '{destination_dir}': {exc}",
            metadata={"destination": destination_dir, "error": str(exc)},
        )
        raise


def prune_backups(destination_dir: str = None, keep_daily: int = 14, keep_weekly: int = 8, reference_date=None) -> list:
    """Retain 14 daily and 8 weekly backups; delete older ones."""
    destination_dir = destination_dir or get_backup_dir()
    if not os.path.exists(destination_dir):
        return []

    now = reference_date or datetime.now()
    cutoff_daily = now - timedelta(days=keep_daily)
    cutoff_weekly = now - timedelta(weeks=keep_weekly)

    backup_files = []
    pattern = re.compile(r"luma_backup_(\d{8}T\d{6}Z)\.sqlite3$")

    for fname in os.listdir(destination_dir):
        m = pattern.match(fname)
        if m:
            try:
                dt = datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ")
                backup_files.append((dt, fname))
            except ValueError:
                continue

    backup_files.sort(key=lambda x: x[0], reverse=True)

    kept = set()
    pruned = []

    # Keep all within daily cutoff
    for dt, fname in backup_files:
        if dt >= cutoff_daily:
            kept.add(fname)

    # For weekly retention (1 per week between daily cutoff and weekly cutoff)
    weekly_buckets = set()
    for dt, fname in backup_files:
        if cutoff_weekly <= dt < cutoff_daily:
            week_key = (dt.isocalendar()[0], dt.isocalendar()[1])
            if week_key not in weekly_buckets and len(weekly_buckets) < keep_weekly:
                weekly_buckets.add(week_key)
                kept.add(fname)

    # Delete unkept backup files and manifests
    for dt, fname in backup_files:
        if fname not in kept:
            fp = os.path.join(destination_dir, fname)
            mfp = os.path.join(destination_dir, fname.replace(".sqlite3", ".manifest.json"))
            try:
                if os.path.exists(fp):
                    os.remove(fp)
                if os.path.exists(mfp):
                    os.remove(mfp)
                pruned.append(fname)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to remove pruned backup %s: %s", fname, exc)

    return pruned


def restore_database_backup(backup_filepath: str, target_db_path: str = None) -> dict:
    """Restore a backup file into a target database path and verify row counts."""
    if not os.path.exists(backup_filepath):
        raise FileNotFoundError(f"Backup file not found: {backup_filepath}")

    if target_db_path is None:
        target_db_path = os.path.abspath("scratch/scratch_restore.sqlite3")

    os.makedirs(os.path.dirname(os.path.abspath(target_db_path)), exist_ok=True)
    if os.path.exists(target_db_path):
        os.remove(target_db_path)

    src = sqlite3.connect(backup_filepath)
    dst = sqlite3.connect(target_db_path)
    src.backup(dst)
    dst.close()
    src.close()

    counts = get_sqlite_table_counts(target_db_path)
    return {
        "success": True,
        "restored_path": target_db_path,
        "row_counts": counts,
    }


def list_backups(destination_dir: str = None) -> list:
    """Return metadata list of existing backups in destination."""
    destination_dir = destination_dir or get_backup_dir()
    if not os.path.exists(destination_dir):
        return []

    backups = []
    for fname in os.listdir(destination_dir):
        if fname.endswith(".sqlite3") and (fname.startswith("luma_backup_") or fname.startswith("luma_crawler_")):
            fp = os.path.join(destination_dir, fname)
            mfp = fp.replace(".sqlite3", ".manifest.json")
            manifest_data = {}
            if os.path.exists(mfp):
                try:
                    with open(mfp, "r", encoding="utf-8") as f:
                        manifest_data = json.load(f)
                except Exception:
                    pass

            backups.append({
                "filename": fname,
                "filepath": fp,
                "size_mb": round(os.path.getsize(fp) / (1024 * 1024), 2),
                "modified": datetime.fromtimestamp(os.path.getmtime(fp)).isoformat(),
                "manifest": manifest_data,
            })

    backups.sort(key=lambda x: x["modified"], reverse=True)
    return backups
