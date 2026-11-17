"""Exercise concurrent SQLite writes from two independent processes."""

from __future__ import annotations

import multiprocessing
import sqlite3
import sys
import tempfile
import time
from pathlib import Path


ROWS_PER_PROCESS = 100
BUSY_TIMEOUT_MS = 60_000


def _write_rows(database_path: str, worker_id: int, start_barrier) -> None:
    connection = sqlite3.connect(database_path, timeout=BUSY_TIMEOUT_MS / 1000)
    connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    start_barrier.wait(timeout=20)
    for row_id in range(ROWS_PER_PROCESS):
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "INSERT INTO concurrency_probe(worker_id, row_id) VALUES (?, ?)",
            (worker_id, row_id),
        )
        time.sleep(0.002)
        connection.commit()
    connection.close()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="luma-sqlite-concurrency-") as temp_dir:
        database_path = str(Path(temp_dir) / "concurrency.sqlite3")
        connection = sqlite3.connect(database_path, timeout=BUSY_TIMEOUT_MS / 1000)
        connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute(
            "CREATE TABLE concurrency_probe "
            "(worker_id INTEGER NOT NULL, row_id INTEGER NOT NULL, "
            "PRIMARY KEY(worker_id, row_id))"
        )
        journal_mode = connection.execute("PRAGMA journal_mode").fetchone()[0]
        connection.close()

        context = multiprocessing.get_context("spawn")
        barrier = context.Barrier(2)
        workers = [
            context.Process(target=_write_rows, args=(database_path, index, barrier))
            for index in range(2)
        ]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=45)
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
                worker.join()
            if worker.exitcode != 0:
                raise RuntimeError(f"SQLite writer exited with code {worker.exitcode}")

        connection = sqlite3.connect(database_path)
        row_count = connection.execute("SELECT count(*) FROM concurrency_probe").fetchone()[0]
        connection.close()
        expected = 2 * ROWS_PER_PROCESS
        if journal_mode.casefold() != "wal" or row_count != expected:
            raise RuntimeError(
                f"SQLite concurrency failed: journal_mode={journal_mode}, "
                f"rows={row_count}, expected={expected}"
            )
        print(
            f"SQLite concurrent writes passed: journal_mode={journal_mode}, "
            f"processes=2, rows={row_count}, busy_timeout_ms={BUSY_TIMEOUT_MS}"
        )
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
