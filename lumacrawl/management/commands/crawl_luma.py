"""Run the Luma Scrapy spider inside a persisted CrawlRun lifecycle."""

import logging
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from lumacrawl.models import CrawlControl, CrawlRun, CrawlTarget, RunProfile
from lumacrawl.run_control import _append_event, _python_executable, finish_run, process_identity_token, process_is_alive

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
            choices=["", "events", "hosts", "event_pages", "manual_queue", "backfill", "profiles", "calendars", "upcoming"],
        )
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--snowball-country", type=str, default="", help="Comma-separated country codes/names for snowball relation following.")
        parser.add_argument("--snowball-region", type=str, default="", help="Comma-separated region/city names for snowball relation following.")
        parser.add_argument("--request-budget", type=int, default=0, help="Hard cap on total requests to issue (0 = unlimited).")
        parser.add_argument("--delay", type=float, default=0.0, help="Download delay between requests in seconds.")
        parser.add_argument("--pagination-limit", type=int, default=100, help="API pagination_limit per sweep request (Luma caps users at 50, calendars up to 100).")
        parser.add_argument("--per-calendar-page-cap", type=int, default=0, help="Max sweep pages per calendar in a single run (0 = unlimited).")
        parser.add_argument("--per-profile-page-cap", type=int, default=0, help="Max sweep pages per user profile in a single run (0 = unlimited).")
        parser.add_argument("--scope", type=str, choices=["IN", "ALL"], default="", help="Crawl scope mode: IN (India events) or ALL (all events). Defaults to settings.CRAWLER_SCOPE.")
        parser.add_argument("--online-event-rule", type=str, choices=["strict", "host_based"], default="", help="Online event rule under IN scope: strict (event timezone is Asia/Kolkata/Calcutta) or host_based (host in DB). Defaults to settings.CRAWLER_ONLINE_EVENT_RULE.")
        parser.add_argument("--lane", type=str, choices=["", "api", "detail"], default="", help="Run as a concurrent secondary worker lane on PostgreSQL (skips single-run active_slot lock).")

    def handle(self, *args, **options):
        scope = (options.get("scope") or getattr(settings, "CRAWLER_SCOPE", "IN")).strip().upper()
        if scope not in ("IN", "ALL"):
            scope = "IN"
        online_event_rule = (options.get("online_event_rule") or getattr(settings, "CRAWLER_ONLINE_EVENT_RULE", "strict")).strip().lower()
        if online_event_rule not in ("strict", "host_based"):
            online_event_rule = "strict"

        lane = (options.get("lane") or "").strip().lower()
        if lane:
            from django.db import connection
            if not getattr(connection.features, "has_select_for_update_skip_locked", False):
                raise CommandError("--lane requires PostgreSQL (SKIP LOCKED support). Use standard single-run mode on SQLite.")
            self.stdout.write(f"Starting concurrent crawler worker lane='{lane}' (scope={scope}, only={options['only'] or 'all'}) ...")
            command = [
                _python_executable(), "-m", "scrapy", "crawl", "luma",
                "-a", f"max_depth={options['max_depth']}",
                "-a", f"max_pages={options['max_pages']}",
                "-a", f"city={options['city']}",
                "-a", f"only={options['only']}",
                "-a", f"dry_run={str(options['dry_run']).lower()}",
                "-a", f"snowball_country={options['snowball_country']}",
                "-a", f"snowball_region={options['snowball_region']}",
                "-a", f"request_budget={options['request_budget']}",
                "-a", f"delay={options['delay']}",
                "-a", f"pagination_limit={options['pagination_limit']}",
                "-a", f"per_calendar_page_cap={options['per_calendar_page_cap']}",
                "-a", f"per_profile_page_cap={options['per_profile_page_cap']}",
                "-a", f"scope={scope}",
                "-a", f"online_event_rule={online_event_rule}",
            ]
            result = subprocess.run(command, cwd=str(Path(settings.BASE_DIR)), check=False)
            if result.returncode != 0:
                raise CommandError(f"Lane '{lane}' exited with status {result.returncode}.")
            self.stdout.write(self.style.SUCCESS(f"Lane '{lane}' finished cleanly."))
            return

        run = self._get_or_create_run(options, scope=scope, online_event_rule=online_event_rule)
        now = timezone.now()
        run.status = CrawlRun.STATUS_RUNNING
        run.scope = scope
        run.online_event_rule = online_event_rule
        run.process_id = os.getpid()
        run.process_identity = process_identity_token(run.process_id)
        run.process_started_at = now
        run.heartbeat_at = now
        run.save(update_fields=["status", "scope", "online_event_rule", "process_id", "process_identity", "process_started_at", "heartbeat_at"])

        if scope == "ALL":
            from lumacrawl.models import Host
            incomplete = Host.objects.filter(excluded=False).exclude(past_events_scope="ALL")
            incomplete_count = incomplete.count()
            cals = incomplete.filter(kind=Host.KIND_CALENDAR).count()
            profs = incomplete.exclude(kind=Host.KIND_CALENDAR).count()
            seeds_requests = int(cals * 1.5 + profs * 1.2)
            # Historical snowball discovery yields ~2.5x expansion in relations
            snowball_multiplier = 2.5
            snowball_requests = int(seeds_requests * snowball_multiplier)
            seeds_storage_mb = (seeds_requests * 90.0) / 1024.0
            snowball_storage_mb = (snowball_requests * 90.0) / 1024.0
            self.stdout.write(self.style.WARNING("=" * 70))
            self.stdout.write(self.style.WARNING("DRY-RUN ESTIMATE (ALL MODE)"))
            self.stdout.write(f"Incomplete hosts under ALL mode: {incomplete_count} (Calendars: {cals}, Profiles: {profs})")
            self.stdout.write(f"Projected requests (Seeds-only): ~{seeds_requests:,} (~{seeds_storage_mb:.1f} MB)")
            self.stdout.write(f"Projected requests (With Snowball growth ~{snowball_multiplier}x): ~{snowball_requests:,} (~{snowball_storage_mb:.1f} MB)")
            self.stdout.write(self.style.WARNING("=" * 70))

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
            _python_executable(),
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
        if options.get("pagination_limit"):
            command.extend(["-a", f"pagination_limit={options['pagination_limit']}"])
        if options.get("per_calendar_page_cap"):
            command.extend(["-a", f"per_calendar_page_cap={options['per_calendar_page_cap']}"])
        if options.get("per_profile_page_cap"):
            command.extend(["-a", f"per_profile_page_cap={options['per_profile_page_cap']}"])
        command.extend(["-a", f"scope={scope}"])
        online_event_rule = (options.get("online_event_rule") or getattr(settings, "CRAWLER_ONLINE_EVENT_RULE", "strict")).strip().lower()
        if online_event_rule:
            command.extend(["-a", f"online_event_rule={online_event_rule}"])
        environment = os.environ.copy()
        environment["SCRAPY_SETTINGS_MODULE"] = "crawler.settings"
        environment["PYTHONUNBUFFERED"] = "1"

        run_kwargs = {"cwd": str(self._get_project_root()), "env": environment, "stdin": subprocess.DEVNULL}
        if os.name == "nt":
            run_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        final_status = CrawlRun.STATUS_COMPLETED
        failure = None
        try:
            result = subprocess.run(command, **run_kwargs)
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

    def _get_or_create_run(self, options, scope="IN", online_event_rule="strict"):
        if options.get("crawl_run_id"):
            try:
                run = CrawlRun.objects.get(pk=options["crawl_run_id"], active_slot=1)
                run.scope = scope
                run.online_event_rule = online_event_rule
                run.save(update_fields=["scope", "online_event_rule"])
                # Ensure any orphaned in_progress targets from prior crashes are reset to pending
                CrawlTarget.objects.filter(status=CrawlTarget.STATUS_IN_PROGRESS).update(
                    status=CrawlTarget.STATUS_PENDING
                )
                return run
            except CrawlRun.DoesNotExist as exc:
                raise CommandError("The requested crawl run is no longer active.") from exc

        # Automatic crash recovery for stale active runs & orphaned in-progress targets.
        # In Docker / container environments, PID namespaces can recycle or mismatch.
        # A run is considered stale if its OS PID is dead OR if its heartbeat has expired.
        active_run = CrawlRun.objects.filter(active_slot=1).first()
        if active_run:
            now = timezone.now()
            timeout_seconds = int(getattr(settings, "RUN_HEARTBEAT_TIMEOUT_SECONDS", 120))
            cutoff = now - timedelta(seconds=timeout_seconds)
            heartbeat = active_run.heartbeat_at or active_run.started_at
            heartbeat_expired = bool(heartbeat and heartbeat < cutoff)
            process_dead = not process_is_alive(active_run.process_id, active_run.process_identity)

            if process_dead or heartbeat_expired:
                reason = "PID was dead" if process_dead else f"heartbeat expired (> {timeout_seconds}s old)"
                with transaction.atomic():
                    active_run.status = CrawlRun.STATUS_STOPPED
                    active_run.active_slot = None
                    active_run.finished_at = now
                    _append_event(active_run, f"Run recovered automatically on restart ({reason}).")
                    active_run.save(update_fields=["status", "active_slot", "finished_at", "events", "heartbeat_at"])
                    recovered = CrawlTarget.objects.filter(status=CrawlTarget.STATUS_IN_PROGRESS).update(
                        status=CrawlTarget.STATUS_PENDING
                    )
                self.stdout.write(
                    self.style.WARNING(
                        f"Recovered stale crawl run #{active_run.pk} ({reason}) "
                        f"and reset {recovered} in-progress targets to pending."
                    )
                )
            else:
                raise CommandError(f"A crawl is already active (run #{active_run.pk}, PID {active_run.process_id}).")

        # In any restart where no live process holds active_slot, reset orphaned in-progress targets
        orphaned = CrawlTarget.objects.filter(status=CrawlTarget.STATUS_IN_PROGRESS).update(
            status=CrawlTarget.STATUS_PENDING
        )
        if orphaned:
            self.stdout.write(
                self.style.WARNING(f"Reset {orphaned} orphaned in-progress targets to pending.")
            )

        try:
            with transaction.atomic():
                if CrawlRun.objects.filter(active_slot=1).exists():
                    raise CommandError("A crawl is already active.")
                profile = RunProfile.objects.filter(slug="quick_refresh").first()
                return CrawlRun.objects.create(
                    profile=profile,
                    status=CrawlRun.STATUS_RUNNING,
                    active_slot=1,
                    scope=scope,
                    online_event_rule=online_event_rule,
                    heartbeat_at=timezone.now(),
                    stats={"pages_fetched": 0, "events_new": 0, "events_changed": 0, "events_cancelled": 0, "hosts_discovered": 0, "blocks_hit": 0, "items_truncated": 0, "items_dropped": 0},
                    events=["Started from the management command."],
                )
        except IntegrityError as exc:
            raise CommandError("A crawl is already active.") from exc

    @staticmethod
    def _get_project_root():
        return Path(__file__).resolve().parents[3]
