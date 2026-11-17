"""Prove Spec 003 migration forward and backward on disposable DB copies."""

from __future__ import annotations

import shutil
import sqlite3
import subprocess
import sys
import tempfile
import multiprocessing
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FORWARD_TARGET = "0010_scheduling_scope_submission"
REVERSE_TARGET = "0006_event_description_status_alter_instagrampost_status"


def _database_url(path: Path) -> str:
    return f"sqlite:///{path.resolve().as_posix()}"


def _run_migration(path: Path, target: str) -> None:
    env = __import__("os").environ.copy()
    env["DATABASE_URL"] = _database_url(path)
    result = subprocess.run(
        [sys.executable, str(ROOT / "manage.py"), "migrate", "lumacrawl", target, "--noinput"],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    print(f"$ python manage.py migrate lumacrawl {target} --noinput")
    if result.stdout:
        print(result.stdout.rstrip())
    if result.stderr:
        print(result.stderr.rstrip(), file=sys.stderr)
    if result.returncode:
        raise RuntimeError(f"Migration to {target} failed with exit code {result.returncode}")


def _attempt_active_run(path: str, worker_id: int, start_barrier, results) -> None:
    with closing(sqlite3.connect(path, timeout=60)) as db:
        db.execute("PRAGMA busy_timeout = 60000")
        start_barrier.wait(timeout=20)
        try:
            cursor = db.execute(
                "INSERT INTO lumacrawl_crawlrun(started_at, finished_at, stats, status, active_slot, events, process_identity) "
                "VALUES (?, NULL, ?, 'running', 1, '[]', '')",
                (datetime.now(timezone.utc).isoformat(), f'{{"worker":{worker_id}}}'),
            )
            db.commit()
            results.put(("created", cursor.lastrowid))
        except sqlite3.IntegrityError:
            results.put(("rejected", None))


def _snapshot(path: Path) -> dict:
    with closing(sqlite3.connect(path)) as db:
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        target_ids = {row[0] for row in db.execute("SELECT id FROM lumacrawl_crawltarget")}
        target_count = len(target_ids)
        host_count = db.execute(
            "SELECT count(*) FROM lumacrawl_crawltarget WHERE kind='host'"
        ).fetchone()[0]
        return {
            "integrity": integrity,
            "target_ids": target_ids,
            "target_count": target_count,
            "host_count": host_count,
        }


def _verify_forward(path: Path, before: dict) -> dict:
    with closing(sqlite3.connect(path)) as db:
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        ids = {row[0] for row in db.execute("SELECT id FROM lumacrawl_crawltarget")}
        kinds = dict(db.execute(
            "SELECT kind, count(*) FROM lumacrawl_crawltarget GROUP BY kind"
        ))
        sources = dict(db.execute(
            "SELECT source, count(*) FROM lumacrawl_crawltarget GROUP BY source"
        ))
    if integrity != "ok" or ids != before["target_ids"]:
        raise RuntimeError("Forward migration changed target IDs or SQLite integrity")
    if "host" in kinds:
        raise RuntimeError("Forward migration left legacy host target kinds")
    print(
        f"Forward proof: targets={len(ids)} (preserved), kinds={kinds}, "
        f"sources={sources}, integrity_check={integrity}"
    )
    context = multiprocessing.get_context("spawn")
    start_barrier = context.Barrier(2)
    results = context.Queue()
    workers = [
        context.Process(target=_attempt_active_run, args=(str(path), worker_id, start_barrier, results))
        for worker_id in range(2)
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=30)
    if any(worker.is_alive() for worker in workers):
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
                worker.join()
        raise RuntimeError("Concurrent active-run attempts did not finish")
    outcomes = [results.get(timeout=5)[0] for _ in workers]
    if any(worker.exitcode != 0 for worker in workers):
        raise RuntimeError(f"Concurrent active-run worker failed: {[worker.exitcode for worker in workers]}")
    if sorted(outcomes) != ["created", "rejected"]:
        raise RuntimeError(f"Expected exactly one active run insert; got {outcomes}")
    with closing(sqlite3.connect(path)) as db:
        db.execute("DELETE FROM lumacrawl_crawlrun WHERE active_slot=1")
        db.commit()
    print("Active-run database race proof: two processes attempted together; one insert was rejected.")
    return {"target_ids": ids, "kinds": kinds}


def _verify_reverse(path: Path, before: dict) -> None:
    with closing(sqlite3.connect(path)) as db:
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        ids = {row[0] for row in db.execute("SELECT id FROM lumacrawl_crawltarget")}
        host_count = db.execute(
            "SELECT count(*) FROM lumacrawl_crawltarget WHERE kind='host'"
        ).fetchone()[0]
    if integrity != "ok" or ids != before["target_ids"]:
        raise RuntimeError("Reverse migration changed target IDs or SQLite integrity")
    if host_count != before["host_count"]:
        raise RuntimeError(
            f"Reverse migration restored {host_count} host targets; expected {before['host_count']}"
        )
    print(
        f"Reverse proof: targets={len(ids)} (preserved), legacy_host_targets={host_count}, "
        f"integrity_check={integrity}"
    )


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python scripts/test_spec003_migration.py <verified-sqlite-backup>", file=sys.stderr)
        return 2
    backup = Path(sys.argv[1]).resolve()
    if not backup.is_file():
        raise FileNotFoundError(backup)

    scratch_root = ROOT / "scratch"
    scratch_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="spec003-migration-", dir=scratch_root) as temp_dir:
        temp = Path(temp_dir)
        forward_copy = temp / "forward.sqlite3"
        reverse_copy = temp / "reverse.sqlite3"
        shutil.copy2(backup, forward_copy)
        shutil.copy2(backup, reverse_copy)
        before = _snapshot(forward_copy)
        if before["integrity"] != "ok":
            raise RuntimeError(f"Backup integrity check failed: {before['integrity']}")
        before_reverse = _snapshot(reverse_copy)
        print(
            f"Source backup copy: targets={before['target_count']}, "
            f"legacy_host_targets={before['host_count']}, integrity_check={before['integrity']}"
        )

        _run_migration(forward_copy, FORWARD_TARGET)
        _verify_forward(forward_copy, before)

        _run_migration(reverse_copy, FORWARD_TARGET)
        _verify_forward(reverse_copy, before_reverse)
        _run_migration(reverse_copy, REVERSE_TARGET)
        _verify_reverse(reverse_copy, before_reverse)

    print("Scratch migration round trip passed; temporary copies removed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
