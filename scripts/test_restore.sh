#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 /path/to/luma_crawler_backup.sqlite3" >&2
  exit 2
fi
BACKUP_FILE="$(realpath -- "$1")"
if [[ ! -f "$BACKUP_FILE" ]]; then
  echo "Backup file not found: $BACKUP_FILE" >&2
  exit 2
fi

PYTHON_BIN="${PYTHON_BIN:-python3}"
"$PYTHON_BIN" - "$BACKUP_FILE" <<'PY'
import sqlite3
import sys
import tempfile
from pathlib import Path

backup_path = Path(sys.argv[1])
with tempfile.TemporaryDirectory(prefix="luma-restore-test-") as scratch:
    restored_path = Path(scratch) / "restored.sqlite3"
    source = sqlite3.connect(backup_path.as_uri() + "?mode=ro", uri=True, timeout=60)
    restored = sqlite3.connect(restored_path, timeout=60)
    try:
        source.backup(restored, pages=256, sleep=0.1)
        integrity = restored.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise SystemExit(f"Scratch restore integrity check failed: {integrity}")
        source_tables = [r[0] for r in source.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )]
        restored_tables = [r[0] for r in restored.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )]
        if source_tables != restored_tables:
            raise SystemExit("Scratch restore table list differs from the backup.")
        for table in source_tables:
            source_count = source.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            restored_count = restored.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            if source_count != restored_count:
                raise SystemExit(f"Scratch restore row count mismatch for {table}.")
    finally:
        restored.close()
        source.close()
print(f"Scratch restore passed: {len(source_tables)} tables; integrity_check={integrity}")
PY
