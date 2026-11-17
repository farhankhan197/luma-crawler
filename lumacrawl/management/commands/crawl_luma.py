"""
management command: crawl_luma
Runs the Luma Scrapy spider with controls.
"""
import logging
import subprocess
import sys

from django.core.management.base import BaseCommand

from lumacrawl.models import CrawlRun

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Run the Luma event crawler."

    def add_arguments(self, parser):
        parser.add_argument("--max-depth", type=int, default=10)
        parser.add_argument("--max-pages", type=int, default=0, help="0 = unlimited")
        parser.add_argument("--city", type=str, default="")
        parser.add_argument("--only", type=str, default="", choices=["", "events", "hosts", "event_pages"])
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        # Create a CrawlRun record
        run = CrawlRun.objects.create(stats={
            "pages_fetched": 0, "events_new": 0, "events_changed": 0,
            "hosts_discovered": 0, "blocks_hit": 0,
        }, status=CrawlRun.STATUS_RUNNING, active_slot=1)

        self.stdout.write(f"Starting crawl run #{run.id} ...")
        self.stdout.write(
            "NOTE: Luma's Terms of Service must be reviewed before a full run. "
            "See README.md for compliance notes."
        )

        # Build scrapy crawl command
        cmd = [
            sys.executable, "-m", "scrapy", "crawl", "luma",
            "-s", "SCRAPY_SETTINGS_MODULE=crawler.settings",
            "-a", f"max_depth={options['max_depth']}",
            "-a", f"max_pages={options['max_pages']}",
            "-a", f"city={options['city']}",
            "-a", f"only={options['only']}",
            "-a", f"dry_run={options['dry_run']}",
            "-a", f"crawl_run_id={run.id}",
        ]

        import os
        env = os.environ.copy()
        env["SCRAPY_SETTINGS_MODULE"] = "crawler.settings"

        final_status = CrawlRun.STATUS_COMPLETED
        try:
            result = subprocess.run(cmd, cwd=str(self._get_project_root()), env=env)
            if result.returncode != 0:
                final_status = CrawlRun.STATUS_FAILED
                self.stderr.write(f"Scrapy exited with code {result.returncode}")
        except KeyboardInterrupt:
            final_status = CrawlRun.STATUS_STOPPED
            self.stdout.write("\nCrawl interrupted by user.")

        from django.utils import timezone
        run.refresh_from_db()
        run.finished_at = timezone.now()
        run.status = final_status
        run.active_slot = None
        run.save(update_fields=["finished_at", "status", "active_slot"])
        self.stdout.write(self.style.SUCCESS(f"Crawl run #{run.id} finished."))

    @staticmethod
    def _get_project_root():
        from pathlib import Path
        return Path(__file__).resolve().parents[3]
