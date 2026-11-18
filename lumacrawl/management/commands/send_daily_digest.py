"""Management command: send_daily_digest."""

from django.core.management.base import BaseCommand
from django.utils import timezone

from lumacrawl.notifications import send_daily_digest


class Command(BaseCommand):
    help = "Send daily digest notification to approvers with pending posts."

    def handle(self, *args, **options):
        now = timezone.now()
        count = send_daily_digest(now=now)
        self.stdout.write(
            self.style.SUCCESS(f"Sent daily digest to {count} approver(s) at {now.isoformat()}.")
        )
