"""Prove the legacy-post migration and reversal on a disposable backup restore."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parents[1]
MIGRATION_SNAPSHOT = (
    PROJECT_DIR / "lumacrawl" / "migrations" / "legacy_instagram_post_statuses.json"
)


def run_manage(database_url: str, *args: str) -> None:
    env = os.environ.copy()
    env["DATABASE_URL"] = database_url
    result = subprocess.run(
        [sys.executable, "manage.py", *args],
        cwd=PROJECT_DIR,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.stdout:
        print(result.stdout, end="")
    if result.returncode:
        if result.stderr:
            print(result.stderr, file=sys.stderr, end="")
        raise subprocess.CalledProcessError(result.returncode, result.args)


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(f"Usage: {Path(sys.argv[0]).name} /path/to/sqlite-backup.sqlite3")

    backup_path = Path(sys.argv[1]).resolve()
    if not backup_path.is_file():
        raise SystemExit(f"Backup file not found: {backup_path}")

    recorded = json.loads(MIGRATION_SNAPSHOT.read_text(encoding="utf-8"))
    expected = {int(row["id"]): row["status"] for row in recorded}
    if len(expected) != 53 or set(expected.values()) != {"scheduled"}:
        raise SystemExit("Migration snapshot must contain exactly 53 scheduled posts.")

    with closing(sqlite3.connect(backup_path.as_uri() + "?mode=ro", uri=True)) as source:
        integrity = source.execute("PRAGMA integrity_check").fetchone()[0]
        source_statuses = dict(
            source.execute(
                "SELECT id, status FROM lumacrawl_instagrampost WHERE id IN (%s)"
                % ",".join("?" for _ in expected),
                tuple(expected),
            ).fetchall()
        )
    if integrity != "ok" or source_statuses != expected:
        raise SystemExit("Backup does not match the recorded legacy post IDs/statuses.")

    scratch_root = PROJECT_DIR / "scratch"
    scratch_root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="migration-check-", dir=scratch_root) as folder:
        scratch_path = Path(folder) / "migration.sqlite3"
        with closing(sqlite3.connect(backup_path.as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(scratch_path)) as target:
                source.backup(target, pages=256, sleep=0.1)

        relative_path = scratch_path.relative_to(PROJECT_DIR).as_posix()
        database_url = f"sqlite:///{relative_path}"
        active_database = (PROJECT_DIR / "db.sqlite3").resolve()
        if scratch_path.resolve() == active_database:
            raise SystemExit("Refusing to run a migration check against the active database.")

        run_manage(database_url, "migrate", "lumacrawl", "0006", "--noinput")
        with closing(sqlite3.connect(scratch_path)) as connection:
            forward_rows = dict(
                connection.execute(
                    "SELECT id, status FROM lumacrawl_instagrampost WHERE id IN (%s)"
                    % ",".join("?" for _ in expected),
                    tuple(expected),
                ).fetchall()
            )
            description_counts = dict(
                connection.execute(
                    "SELECT description_status, COUNT(*) FROM lumacrawl_event "
                    "GROUP BY description_status"
                ).fetchall()
            )
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(lumacrawl_event)")
            }
        if len(forward_rows) != 53 or set(forward_rows.values()) != {"draft"}:
            raise SystemExit("Forward migration did not draft exactly the recorded 53 posts.")
        if "description_status" not in columns or not description_counts.get("present"):
            raise SystemExit("Forward migration did not backfill event description status.")

        sentinel_code = (
            "from django.utils import timezone; "
            "from lumacrawl.models import Event, InstagramPost; "
            "event=Event.objects.exclude(id__in=InstagramPost.objects.values('event_id')).first(); "
            "post=InstagramPost.objects.create(event=event, caption='scratch sentinel', "
            "scheduled_at=timezone.now(), status='published'); print(post.pk)"
        )
        result = subprocess.run(
            [sys.executable, "manage.py", "shell", "-c", sentinel_code],
            cwd=PROJECT_DIR,
            env={**os.environ, "DATABASE_URL": database_url},
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode:
            if result.stderr:
                print(result.stderr, file=sys.stderr, end="")
            raise subprocess.CalledProcessError(result.returncode, result.args)
        if result.stdout:
            print(result.stdout, end="")
        sentinel_id = int(result.stdout.strip().splitlines()[-1])

        run_manage(database_url, "migrate", "lumacrawl", "0005", "--noinput")
        with closing(sqlite3.connect(scratch_path)) as connection:
            restored = dict(
                connection.execute(
                    "SELECT id, status FROM lumacrawl_instagrampost WHERE id IN (%s)"
                    % ",".join("?" for _ in expected),
                    tuple(expected),
                ).fetchall()
            )
            sentinel = connection.execute(
                "SELECT status FROM lumacrawl_instagrampost WHERE id=?", (sentinel_id,)
            ).fetchone()
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(lumacrawl_event)")
            }
        if restored != expected:
            raise SystemExit("Reverse migration did not restore only the saved statuses for all 53 IDs.")
        if sentinel != ("published",):
            raise SystemExit("Reverse migration changed a post that was not in the recorded ID list.")
        if "description_status" in columns:
            raise SystemExit("Reverse migration did not remove the added event field.")

        print(
            f"Scratch migration round trip passed: 53 recorded IDs restored; "
            f"unrecorded post {sentinel_id} stayed published."
        )


if __name__ == "__main__":
    main()
