"""The legacy Instagram publisher is disabled pending the approved Practice workflow."""

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Disabled legacy Instagram publisher. No posts can be planned or published by this command."

    def add_arguments(self, parser):
        parser.add_argument("--plan", action="store_true")
        parser.add_argument("--publish", action="store_true")
        parser.add_argument("--posts-per-day", type=int, default=2)
        parser.add_argument("--start-date", type=str, default="")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--csv-output", default="")

    def handle(self, *args, **options):
        raise CommandError(
            "Legacy Instagram publishing is disabled. No posts were planned or published. "
            "Live publishing is unavailable before Spec 008."
        )
