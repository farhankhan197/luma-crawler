"""Management command: publish_due_posts."""

from django.core.management.base import BaseCommand
from django.utils import timezone

from lumacrawl.practice_publisher import publish_due_posts


class Command(BaseCommand):
    help = "Run pre-publish check and record practice publish logs for due scheduled posts."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Simulate without writing logs or transitioning state.",
        )

    def handle(self, *args, **options):
        now = timezone.now()
        published = publish_due_posts(now=now)
        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully processed due posts at {now.isoformat()}. Published count: {len(published)}."
            )
        )
