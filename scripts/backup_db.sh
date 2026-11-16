#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"
BACKUP_DIR="${LUMA_BACKUP_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/luma_crawler/backups}"
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

PYTHON_BIN="${PYTHON_BIN:-python3}"
"$PYTHON_BIN" - "$PROJECT_DIR" "$BACKUP_DIR" <<'PY'
import hashlib
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

project_dir = Path(sys.argv[1]).resolve()
backup_dir = Path(sys.argv[2]).resolve()
database_url = os.environ.get("DATABASE_URL", "")
if not database_url:
    env_file = project_dir / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("DATABASE_URL="):
                database_url = line.split("=", 1)[1].strip().strip("\"'")
                break
if os.environ.get("LUMA_SQLITE_PATH"):
    source_path = Path(os.environ["LUMA_SQLITE_PATH"])
elif not database_url:
    source_path = project_dir / "db.sqlite3"
elif database_url.startswith("sqlite:////"):
    source_path = Path("/" + unquote(database_url[len("sqlite:////"):].split("?", 1)[0]))
elif database_url.startswith("sqlite:///"):
    source_path = project_dir / unquote(database_url[len("sqlite:///"):].split("?", 1)[0])
else:
    raise SystemExit("This backup script supports SQLite databases only.")
source_path = source_path.resolve()
if not source_path.is_file():
    raise SystemExit(f"SQLite database does not exist: {source_path}")

stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
backup_path = backup_dir / f"luma_crawler_{stamp}.sqlite3"
manifest_path = backup_dir / f"luma_crawler_{stamp}.manifest.json"
partial_path = backup_dir / f".{backup_path.name}.partial"
partial_manifest = backup_dir / f".{manifest_path.name}.partial"
if backup_path.exists() or manifest_path.exists() or partial_path.exists():
    raise SystemExit(f"Backup destination already exists for timestamp {stamp}.")

source = sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True, timeout=60)
target = sqlite3.connect(partial_path, timeout=60)
try:
    source.backup(target, pages=256, sleep=0.1)
    integrity = target.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        raise RuntimeError(f"Backup integrity check failed: {integrity}")
    source_tables = [r[0] for r in source.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )]
    target_tables = [r[0] for r in target.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )]
    if source_tables != target_tables:
        raise RuntimeError("Backup table list does not match the source database.")
    table_counts = {}
    for table in source_tables:
        source_count = source.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        target_count = target.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        if source_count != target_count:
            raise RuntimeError(f"Row count mismatch for {table}: {source_count} != {target_count}")
        table_counts[table] = target_count
finally:
    target.close()
    source.close()

os.chmod(partial_path, 0o600)
digest = hashlib.sha256(partial_path.read_bytes()).hexdigest()
manifest = {
    "created_utc": datetime.now(timezone.utc).isoformat(),
    "source_database": str(source_path),
    "backup_file": backup_path.name,
    "size_bytes": partial_path.stat().st_size,
    "sha256": digest,
    "integrity_check": integrity,
    "table_counts": table_counts,
}
partial_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
os.chmod(partial_manifest, 0o600)
os.replace(partial_path, backup_path)
os.replace(partial_manifest, manifest_path)
print(f"Backup: {backup_path}")
print(f"Manifest: {manifest_path}")
print(f"SQLite integrity_check: {integrity}")
print(f"Tables verified: {len(table_counts)}")
print(f"SHA-256: {digest}")
PY
