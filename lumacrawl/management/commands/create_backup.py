"""Management command: create_backup (Spec 007 / REQ-007-03)."""

from django.core.management.base import BaseCommand
from lumacrawl.backups import create_database_backup


class Command(BaseCommand):
    help = "Create an online database backup with manifest and apply retention policy."

    def add_arguments(self, parser):
        parser.add_argument("--destination", default=None, help="Backup destination directory.")
        parser.add_argument("--s3", action="store_true", help="Upload backup to S3 bucket if configured.")

    def handle(self, *args, **options):
        dest = options.get("destination")
        s3 = options.get("s3")
        info = create_database_backup(destination_dir=dest, s3_upload=s3)
        self.stdout.write(
            self.style.SUCCESS(
                f"Backup created: {info['filepath']} ({info['size']} bytes, SHA-256: {info['sha256'][:16]}...)"
            )
        )
