"""Archive uncompressed raw_json payloads from Event and Host to gzipped JSONL files.

Safe by default: runs in dry-run mode unless --apply is passed.
When --apply is passed, writes verified .jsonl.gz archives to --out-dir first,
then clears raw_json to {} only for rows successfully archived.
"""
import gzip
import json
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from lumacrawl.models import Event, Host


class Command(BaseCommand):
    help = "Archive Event/Host raw_json blobs to gzipped JSONL files and optionally shrink the hot DB."

    def add_arguments(self, parser):
        parser.add_argument(
            "--out-dir",
            default=str(Path(settings.BASE_DIR) / "exports" / "archives"),
            help="Directory to write .jsonl.gz archive files.",
        )
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Write archive files and clear archived raw_json blobs from the database.",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=500,
            help="Number of rows to process per batch.",
        )
        parser.add_argument(
            "--vacuum",
            action="store_true",
            help="Run SQLite VACUUM after clearing raw_json (requires no active writer).",
        )

    def handle(self, *args, **options):
        out_dir = Path(options["out_dir"])
        apply_changes = options["apply"]
        batch_size = max(50, options["batch_size"])
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

        total_saved = 0
        for label, model in (("events", Event), ("hosts", Host)):
            qs = model.objects.exclude(raw_json={}).exclude(raw_json__isnull=True).order_by("pk")
            count = qs.count()
            approx_bytes = sum(len(json.dumps(r, ensure_ascii=False)) for r in qs.values_list("raw_json", flat=True)[:200])
            sample_n = min(count, 200)
            est_mb = (approx_bytes / sample_n * count / (1024 * 1024)) if sample_n else 0.0
            total_saved += est_mb

            if not apply_changes:
                self.stdout.write(f"[DRY RUN] {label}: {count:,} rows with non-empty raw_json (~{est_mb:.1f} MB)")
                continue

            if count == 0:
                self.stdout.write(f"{label}: nothing to archive.")
                continue

            out_dir.mkdir(parents=True, exist_ok=True)
            archive_path = out_dir / f"{label}_raw_json_{ts}.jsonl.gz"
            written = 0
            pks = []
            with gzip.open(archive_path, "wt", encoding="utf-8") as fh:
                for pk, luma_id, payload in qs.values_list("pk", "luma_id", "raw_json").iterator(chunk_size=batch_size):
                    fh.write(json.dumps({"id": pk, "luma_id": luma_id, "raw_json": payload}, ensure_ascii=False) + "\n")
                    pks.append(pk)
                    written += 1

            archive_mb = archive_path.stat().st_size / (1024 * 1024)
            if written != count:
                self.stderr.write(f"ERROR: expected {count} {label} rows, wrote {written}; DB NOT modified.")
                continue

            for i in range(0, len(pks), batch_size):
                chunk = pks[i : i + batch_size]
                with transaction.atomic():
                    model.objects.filter(pk__in=chunk).update(raw_json={})

            self.stdout.write(self.style.SUCCESS(
                f"Archived {written:,} {label} rows -> {archive_path} ({archive_mb:.1f} MB gzipped); cleared raw_json."
            ))

        if not apply_changes:
            self.stdout.write(f"\nEstimated hot DB raw_json payload: ~{total_saved:.1f} MB. Re-run with --apply to archive and clear.")
            return

        if options["vacuum"]:
            from django.db import connection
            if connection.vendor == "sqlite":
                self.stdout.write("Running SQLite VACUUM...")
                with connection.cursor() as cursor:
                    cursor.execute("VACUUM")
                self.stdout.write(self.style.SUCCESS("VACUUM complete."))
            else:
                self.stdout.write("Skipping VACUUM (not SQLite; run VACUUM FULL manually on Postgres if desired).")
