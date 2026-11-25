"""Scheduler heartbeat and crawler process watchdog."""

import time
from django.utils import timezone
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
        import os
        from django.conf import settings

        log_dir = os.path.join(settings.BASE_DIR, "logs")
        os.makedirs(log_dir, exist_ok=True)
        log_file_path = os.path.join(log_dir, "scheduler.log")

        while True:
            now_str = timezone.now().strftime("%Y-%m-%d %H:%M:%S UTC")
            actions = scheduler_tick()
            published = publish_due_posts()
            line = f"[{now_str}] Scheduler heartbeat recorded; actions: {len(actions)}; published: {len(published)}."
            try:
                if self.stdout:
                    self.stdout.write(line)
                    self.stdout.flush()
            except Exception:
                pass
            try:
                with open(log_file_path, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except Exception:
                pass
            if options["once"]:
                return
            time.sleep(interval)
