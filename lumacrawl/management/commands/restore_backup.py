"""Management command: restore_backup (Spec 007 / REQ-007-03)."""

from django.core.management.base import BaseCommand
from lumacrawl.backups import restore_database_backup


class Command(BaseCommand):
    help = "Restore a database backup into a target scratch database and verify row counts."

    def add_arguments(self, parser):
        parser.add_argument("backup_file", help="Path to backup sqlite3 file.")
        parser.add_argument("--target", default=None, help="Target database path (defaults to scratch/scratch_restore.sqlite3).")

    def handle(self, *args, **options):
        backup_file = options["backup_file"]
        target = options.get("target")
        res = restore_database_backup(backup_file, target_db_path=target)
        self.stdout.write(
            self.style.SUCCESS(
                f"Backup restored successfully to {res['restored_path']}. Verified row counts: {res['row_counts']}"
            )
        )
