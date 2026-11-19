"""Run the Luma Scrapy spider inside a persisted CrawlRun lifecycle."""

import logging
import os
import subprocess
import sys
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from lumacrawl.models import CrawlControl, CrawlRun, RunProfile
from lumacrawl.run_control import finish_run, process_identity_token

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Run the Luma event crawler for a persisted crawl run."

    def add_arguments(self, parser):
        parser.add_argument("--crawl-run-id", type=int, help="Attach to a run created by the platform.")
        parser.add_argument("--max-depth", type=int, default=10)
        parser.add_argument("--max-pages", type=int, default=0, help="0 = unlimited")
        parser.add_argument("--city", type=str, default="")
        parser.add_argument(
            "--only",
            type=str,
            default="",
            choices=["", "events", "hosts", "event_pages", "manual_queue", "backfill"],
        )
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--snowball-country", type=str, default="", help="Comma-separated country codes/names for snowball relation following.")
        parser.add_argument("--snowball-region", type=str, default="", help="Comma-separated region/city names for snowball relation following.")
        parser.add_argument("--request-budget", type=int, default=0, help="Hard cap on total requests to issue (0 = unlimited).")
        parser.add_argument("--delay", type=float, default=0.0, help="Download delay between requests in seconds.")

    def handle(self, *args, **options):
        run = self._get_or_create_run(options)
        now = timezone.now()
        run.status = CrawlRun.STATUS_RUNNING
        run.process_id = os.getpid()
        run.process_identity = process_identity_token(run.process_id)
        run.process_started_at = now
        run.heartbeat_at = now
        run.save(update_fields=["status", "process_id", "process_identity", "process_started_at", "heartbeat_at"])

        control = CrawlControl.get_solo()
        control.state = CrawlControl.STATE_RUNNING
        control.pause_reason = ""
        control.save(update_fields=["state", "pause_reason", "updated_at"])

        self.stdout.write(f"Starting crawl run #{run.pk} ...")
        self.stdout.write(
            "NOTE: Luma's Terms of Service must be reviewed before a full run. "
            "See README.md for compliance notes."
        )

        command = [
            sys.executable,
            "-m",
            "scrapy",
            "crawl",
            "luma",
            "-s",
            "SCRAPY_SETTINGS_MODULE=crawler.settings",
            "-a",
            f"max_depth={options['max_depth']}",
            "-a",
            f"max_pages={options['max_pages']}",
            "-a",
            f"city={options['city']}",
            "-a",
            f"only={options['only']}",
            "-a",
            f"dry_run={options['dry_run']}",
            "-a",
            f"crawl_run_id={run.pk}",
        ]
        if options.get("snowball_country"):
            command.extend(["-a", f"snowball_country={options['snowball_country']}"])
        if options.get("snowball_region"):
            command.extend(["-a", f"snowball_region={options['snowball_region']}"])
        if options.get("request_budget"):
            command.extend(["-a", f"request_budget={options['request_budget']}"])
            command.extend(["-s", f"CLOSESPIDER_PAGECOUNT={options['request_budget']}"])
        if options.get("delay"):
            command.extend(["-s", f"DOWNLOAD_DELAY={options['delay']}"])
            command.extend(["-s", f"AUTOTHROTTLE_START_DELAY={options['delay']}"])
        environment = os.environ.copy()
        environment["SCRAPY_SETTINGS_MODULE"] = "crawler.settings"

        final_status = CrawlRun.STATUS_COMPLETED
        failure = None
        try:
            result = subprocess.run(command, cwd=str(self._get_project_root()), env=environment)
            if result.returncode != 0:
                final_status = CrawlRun.STATUS_FAILED
                failure = f"Scrapy exited with code {result.returncode}."
        except KeyboardInterrupt:
            final_status = CrawlRun.STATUS_STOPPED
            failure = "Run stopped after an interrupt."
        except OSError as exc:
            final_status = CrawlRun.STATUS_FAILED
            failure = "Scrapy could not be started."
            logger.exception("Could not start Scrapy for run %s", run.pk)
            self.stderr.write(failure)
        finally:
            control.refresh_from_db()
            if control.state == CrawlControl.STATE_STOPPED and final_status == CrawlRun.STATUS_COMPLETED:
                final_status = CrawlRun.STATUS_STOPPED
            finish_run(
                run_id=run.pk,
                status=final_status,
                message=failure or "Crawl finished.",
            )

        self.stdout.write(self.style.SUCCESS(f"Crawl run #{run.pk} finished as {final_status}."))
        if failure and final_status == CrawlRun.STATUS_FAILED:
            raise CommandError(failure)

    def _get_or_create_run(self, options):
        if options["crawl_run_id"]:
            try:
                return CrawlRun.objects.get(pk=options["crawl_run_id"], active_slot=1)
            except CrawlRun.DoesNotExist as exc:
                raise CommandError("The requested crawl run is no longer active.") from exc

        try:
            with transaction.atomic():
                if CrawlRun.objects.filter(active_slot=1).exists():
                    raise CommandError("A crawl is already active.")
                profile = RunProfile.objects.filter(slug="quick_refresh").first()
                return CrawlRun.objects.create(
                    profile=profile,
                    status=CrawlRun.STATUS_RUNNING,
                    active_slot=1,
                    heartbeat_at=timezone.now(),
                    stats={"pages_fetched": 0, "events_new": 0, "events_changed": 0, "hosts_discovered": 0, "blocks_hit": 0},
                    events=["Started from the management command."],
                )
        except IntegrityError as exc:
            raise CommandError("A crawl is already active.") from exc

    @staticmethod
    def _get_project_root():
        return Path(__file__).resolve().parents[3]
