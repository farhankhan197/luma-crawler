"""Management command: expire_posts."""

from django.core.management.base import BaseCommand
from django.utils import timezone

from lumacrawl.expiry import expire_stale_posts


class Command(BaseCommand):
    help = "Expire Draft and In review posts whose events have started."

    def handle(self, *args, **options):
        now = timezone.now()
        expired = expire_stale_posts(now=now)
        self.stdout.write(
            self.style.SUCCESS(f"Expired {len(expired)} stale posts at {now.isoformat()}.")
        )
