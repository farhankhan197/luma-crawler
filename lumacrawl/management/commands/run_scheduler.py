"""Scheduler heartbeat and crawler process watchdog."""

import time

from django.core.management.base import BaseCommand, CommandError

from lumacrawl.practice_publisher import publish_due_posts
from lumacrawl.run_control import scheduler_tick


class Command(BaseCommand):
    help = "Update scheduler health and fail runs whose process has died."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Run one scheduler tick and exit.")
        parser.add_argument("--interval", type=float, default=10, help="Seconds between scheduler ticks.")

    def handle(self, *args, **options):
        interval = options["interval"]
        if interval < 1:
            raise CommandError("--interval must be at least one second.")
        while True:
            actions = scheduler_tick()
            published = publish_due_posts()
            self.stdout.write(
                f"Scheduler heartbeat recorded; actions: {len(actions)}; published: {len(published)}."
            )
            if options["once"]:
                return
            time.sleep(interval)
